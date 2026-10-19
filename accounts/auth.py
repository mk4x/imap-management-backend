from django.contrib.auth.models import User
from django.http import HttpRequest
from ninja.errors import HttpError
from ninja.security import HttpBearer

from .tokens import read_token


def get_staff_user(user_id: int) -> User | None:
    return User.objects.filter(
        pk=user_id, is_active=True, is_staff=True
    ).first()


class StaffAuth(HttpBearer):
    def authenticate(self, request: HttpRequest, token: str) -> User | None:
        user_id = read_token(token, "access")
        if user_id is None:
            return None
        user = get_staff_user(user_id)
        if user is not None:
            request.user = user
        return user


class SuperuserAuth(StaffAuth):
    def authenticate(self, request: HttpRequest, token: str) -> User | None:
        user = super().authenticate(request, token)
        if user is not None and not user.is_superuser:
            raise HttpError(403, "Superuser required")
        return user
