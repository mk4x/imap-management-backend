from django.contrib.auth import authenticate, get_user_model
from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError

from .auth import StaffAuth, get_staff_user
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
    User = get_user_model()
    staff_users = User.objects.filter(is_staff=True)
    return [{"id": user.pk, "username": user.username} for user in staff_users]
