from django.contrib.auth.models import User
from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security import HttpBearer

from .tokens import read_token

ADMIN_GROUP = "admin"


def get_staff_user(user_id: int) -> User | None:
    return User.objects.filter(
        pk=user_id, is_active=True, is_staff=True
    ).first()


def is_admin(user: User) -> bool:
    if user.is_superuser:
        return True
    # all() instead of filter() so prefetch_related("groups") is used
    return any(group.name == ADMIN_GROUP for group in user.groups.all())


def get_role(user: User) -> str:
    if user.is_superuser:
        return "superadmin"
    if is_admin(user):
        return "admin"
    return "worker"


class StaffAuth(HttpBearer):
    def authenticate(self, request: HttpRequest, token: str) -> User | None:
        user_id = read_token(token, "access")
        if user_id is None:
            return None
        user = get_staff_user(user_id)
        if user is not None:
            request.user = user
        return user


class AdminAuth(StaffAuth):
    def authenticate(self, request: HttpRequest, token: str) -> User | None:
        user = super().authenticate(request, token)
        if user is not None and not is_admin(user):
            raise HttpError(403, "Admin required")
        return user


class SuperuserAuth(StaffAuth):
    def authenticate(self, request: HttpRequest, token: str) -> User | None:
        user = super().authenticate(request, token)
        if user is not None and not user.is_superuser:
            raise HttpError(403, "Superuser required")
        return user
