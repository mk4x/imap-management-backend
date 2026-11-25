from typing import Literal

from django.contrib.auth import authenticate
from django.contrib.auth.models import Group, User
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja import Status as ResponseStatus
from ninja.errors import HttpError

from .auth import (
    ADMIN_GROUP,
    AdminAuth,
    StaffAuth,
    SuperuserAuth,
    get_role,
    get_staff_user,
)
from .tokens import create_token, read_token

router = Router(tags=["auth"])


class LoginIn(Schema):
    username: str
    password: str


class TokenPair(Schema):
    access: str
    refresh: str


class RefreshIn(Schema):
    refresh: str


class AccessToken(Schema):
    access: str


class Me(Schema):
    id: int
    username: str
    role: Literal["worker", "admin", "superadmin"]

    @staticmethod
    def resolve_role(obj: User) -> str:
        return get_role(obj)


# superadmin is left out on purpose, superusers are only made in /admin/
Role = Literal["worker", "admin"]


class UserIn(Schema):
    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=8)


class RoleIn(Schema):
    role: Role


def set_role(user: User, role: str) -> None:
    group = Group.objects.get(name=ADMIN_GROUP)
    if role == "admin":
        user.groups.add(group)
    else:
        user.groups.remove(group)


@router.post("/auth/login", response=TokenPair)
def login(request: HttpRequest, payload: LoginIn):
    user = authenticate(
        request, username=payload.username, password=payload.password
    )
    if user is None or not user.is_staff:
        raise HttpError(401, "Invalid username or password")
    return {
        "access": create_token(user.pk, "access"),
        "refresh": create_token(user.pk, "refresh"),
    }


@router.post("/auth/refresh", response=AccessToken)
def refresh(request: HttpRequest, payload: RefreshIn):
    user_id = read_token(payload.refresh, "refresh")
    if user_id is None or get_staff_user(user_id) is None:
        raise HttpError(401, "Invalid or expired refresh token")
    return {"access": create_token(user_id, "access")}


@router.get("/auth/me", response=Me, auth=StaffAuth())
def me(request: HttpRequest):
    return request.user


@router.get("/staff/users", response=list[Me], auth=StaffAuth())
def list_staff_users(request: HttpRequest):
    return User.objects.filter(is_staff=True, is_active=True).prefetch_related(
        "groups"
    )


# admins only make workers (UC-14), giving admin rights is superuser (UC-15)
@router.post("/staff/users", response={201: Me}, auth=AdminAuth())
def create_worker(request: HttpRequest, payload: UserIn):
    if User.objects.filter(username=payload.username).exists():
        raise HttpError(409, "A user with this username already exists")
    user = User.objects.create_user(
        payload.username, password=payload.password, is_staff=True
    )
    return ResponseStatus(201, user)


@router.patch("/staff/users/{user_id}", response=Me, auth=SuperuserAuth())
def change_role(request: HttpRequest, user_id: int, payload: RoleIn):
    user = get_object_or_404(User, pk=user_id, is_staff=True)
    set_role(user, payload.role)
    return user
