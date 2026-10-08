import pytest
from django.contrib.auth.models import User

from .tokens import create_token


@pytest.fixture
def staff(db):
    return User.objects.create_user("worker", password="secret", is_staff=True)


def login(client, username, password):
    return client.post(
        "/api/v1/auth/login",
        {"username": username, "password": password},
        content_type="application/json",
    )


def test_staff_can_login(client, staff):
    response = login(client, "worker", "secret")
    assert response.status_code == 200
    access = response.json()["access"]
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}
    )
    assert response.json()["username"] == "worker"


def test_non_staff_cannot_login(client, db):
    User.objects.create_user("student", password="secret")
    assert login(client, "student", "secret").status_code == 401


def test_refresh_gives_new_access_token(client, staff):
    refresh = login(client, "worker", "secret").json()["refresh"]
    response = client.post(
        "/api/v1/auth/refresh",
        {"refresh": refresh},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert "access" in response.json()


def test_refresh_token_cannot_be_used_as_access(client, staff):
    refresh = create_token(staff.pk, "refresh")
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {refresh}"}
    )
    assert response.status_code == 401
