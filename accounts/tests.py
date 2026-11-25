import pytest
from django.contrib.auth.models import Group, User
from ninja.errors import HttpError

from .auth import ADMIN_GROUP, AdminAuth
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


def test_list_staff_users_only_active_staff(client, staff):
    User.objects.create_user("student")
    User.objects.create_user("former", is_staff=True, is_active=False)
    token = create_token(staff.pk, "access")
    response = client.get(
        "/api/v1/staff/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    assert response.json() == [
        {"id": staff.pk, "username": "worker", "role": "worker"}
    ]


def test_list_staff_users_requires_staff(client, db):
    assert client.get("/api/v1/staff/users").status_code == 401


def me_role(client, user):
    token = create_token(user.pk, "access")
    response = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    return response.json()["role"]


def test_me_shows_role(client, staff):
    admin = User.objects.create_user("boss", is_staff=True)
    admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
    superuser = User.objects.create_user(
        "root", is_staff=True, is_superuser=True
    )
    assert me_role(client, staff) == "worker"
    assert me_role(client, admin) == "admin"
    assert me_role(client, superuser) == "superadmin"


def test_admin_auth_rejects_worker(rf, staff):
    token = create_token(staff.pk, "access")
    with pytest.raises(HttpError) as error:
        AdminAuth().authenticate(rf.get("/"), token)
    assert error.value.status_code == 403


def test_admin_auth_allows_admin(rf, staff):
    staff.groups.add(Group.objects.get(name=ADMIN_GROUP))
    token = create_token(staff.pk, "access")
    assert AdminAuth().authenticate(rf.get("/"), token) == staff


@pytest.fixture
def root(db):
    return User.objects.create_user("root", is_staff=True, is_superuser=True)


def send(client, method, url, user, data):
    token = create_token(user.pk, "access")
    return getattr(client, method)(
        url,
        data,
        content_type="application/json",
        headers={"Authorization": f"Bearer {token}"},
    )


def test_admin_creates_worker(client, staff):
    staff.groups.add(Group.objects.get(name=ADMIN_GROUP))
    data = {"username": "new", "password": "longpassword"}
    response = send(client, "post", "/api/v1/staff/users", staff, data)
    assert response.status_code == 201
    assert response.json()["role"] == "worker"
    assert login(client, "new", "longpassword").status_code == 200


def test_superuser_changes_role(client, root, staff):
    url = f"/api/v1/staff/users/{staff.pk}"
    response = send(client, "patch", url, root, {"role": "admin"})
    assert response.json()["role"] == "admin"
