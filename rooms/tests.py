from io import BytesIO

import pytest
import qrcode
from django.contrib.auth.models import User

from accounts.tokens import create_token
from issues.models import Issue

from .models import Room


def test_get_room(client, db):
    room = Room.objects.create(code="u20", building="Odense", floor=1)
    response = client.get(f"/api/v1/rooms/{room.qr_token}")
    assert response.status_code == 200
    assert response.json() == {
        "code": "U20",
        "name": "",
        "building": "Odense",
        "floor": 1,
    }


def test_get_room_unknown_token(client, db):
    response = client.get("/api/v1/rooms/unknown")
    assert response.status_code == 404


def test_room_qr(client, db, settings):
    settings.FRONTEND_URL = "https://imap.example/"
    room = Room.objects.create(code="U20", building="Odense", floor=1)
    staff = User.objects.create_user("worker", is_staff=True)
    token = create_token(staff.pk, "access")
    response = client.get(
        f"/api/v1/staff/rooms/{room.pk}/qr",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response["Content-Type"] == "image/png"
    expected = BytesIO()
    qrcode.make(f"https://imap.example/report/{room.qr_token}").save(expected)
    assert response.content == expected.getvalue()


def test_room_qr_requires_staff(client, db):
    room = Room.objects.create(code="U20", building="Odense", floor=1)
    assert client.get(f"/api/v1/staff/rooms/{room.pk}/qr").status_code == 401


@pytest.fixture
def auth(db):
    staff = User.objects.create_user("worker", is_staff=True)
    return {"Authorization": f"Bearer {create_token(staff.pk, 'access')}"}


@pytest.fixture
def admin_auth(db):
    admin = User.objects.create_user("admin", is_staff=True, is_superuser=True)
    return {"Authorization": f"Bearer {create_token(admin.pk, 'access')}"}


@pytest.fixture
def room(db):
    return Room.objects.create(code="U20", building="Odense", floor=1)


def send(client, method, url, auth, data=None):
    return getattr(client, method)(
        url, data, content_type="application/json", headers=auth
    )


@pytest.mark.parametrize(
    "method, url",
    [
        ("get", "/api/v1/staff/rooms"),
        ("post", "/api/v1/staff/rooms"),
        ("patch", "/api/v1/staff/rooms/1"),
        ("delete", "/api/v1/staff/rooms/1"),
    ],
)
def test_room_admin_requires_staff(client, db, method, url):
    assert send(client, method, url, {}, {}).status_code == 401


@pytest.mark.parametrize(
    "method, url",
    [
        ("post", "/api/v1/staff/rooms"),
        ("patch", "/api/v1/staff/rooms/1"),
        ("delete", "/api/v1/staff/rooms/1"),
    ],
)
def test_room_changes_require_superuser(client, auth, method, url):
    assert send(client, method, url, auth, {}).status_code == 403


def test_list_rooms(client, auth, room):
    response = client.get("/api/v1/staff/rooms", headers=auth)
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "id": room.pk,
                "code": "U20",
                "name": "",
                "building": "Odense",
                "floor": 1,
            }
        ],
        "count": 1,
    }


def test_create_room(client, admin_auth):
    data = {"code": " u30 ", "building": "Odense", "floor": 3}
    response = send(client, "post", "/api/v1/staff/rooms", admin_auth, data)
    assert response.status_code == 201
    assert response.json()["code"] == "U30"
    assert Room.objects.get(code="U30").qr_token


def test_create_room_duplicate_code(client, admin_auth, room):
    data = {"code": "u20", "building": "Odense", "floor": 1}
    response = send(client, "post", "/api/v1/staff/rooms", admin_auth, data)
    assert response.status_code == 409
    assert Room.objects.count() == 1


def test_patch_room_changes_only_sent_fields(client, admin_auth, room):
    url = f"/api/v1/staff/rooms/{room.pk}"
    response = send(client, "patch", url, admin_auth, {"floor": 4})
    assert response.status_code == 200
    room.refresh_from_db()
    assert (room.floor, room.building, room.code) == (4, "Odense", "U20")


def test_patch_room_duplicate_code(client, admin_auth, room):
    other = Room.objects.create(code="U30", building="Odense", floor=3)
    url = f"/api/v1/staff/rooms/{other.pk}"
    response = send(client, "patch", url, admin_auth, {"code": "U20"})
    assert response.status_code == 409


def test_patch_room_null_rejected(client, admin_auth, room):
    url = f"/api/v1/staff/rooms/{room.pk}"
    response = send(client, "patch", url, admin_auth, {"floor": None})
    assert response.status_code == 400


def test_delete_room(client, admin_auth, room):
    url = f"/api/v1/staff/rooms/{room.pk}"
    response = send(client, "delete", url, admin_auth)
    assert response.status_code == 204
    assert not Room.objects.exists()


def test_delete_room_with_issues(client, admin_auth, room):
    Issue.objects.create(room=room, category="it_av", description="Broken")
    url = f"/api/v1/staff/rooms/{room.pk}"
    response = send(client, "delete", url, admin_auth)
    assert response.status_code == 409
    assert Room.objects.exists()


def test_room_qr_unknown_room(client, auth):
    response = client.get("/api/v1/staff/rooms/9999/qr", headers=auth)
    assert response.status_code == 404


def test_list_rooms_search_and_building(client, auth, room):
    Room.objects.create(
        code="U1", name="Auditorium", building="Odense", floor=0
    )
    url = "/api/v1/staff/rooms"
    by_name = client.get(f"{url}?search=audit", headers=auth).json()
    assert [r["code"] for r in by_name["items"]] == ["U1"]
    by_building = client.get(f"{url}?building=odense", headers=auth).json()
    assert [r["code"] for r in by_building["items"]] == ["U1", "U20"]


def test_list_buildings_public(client, room):
    Room.objects.create(code="U21", building="Odense", floor=1)
    Room.objects.create(code="U30", building="Odense", floor=3)
    Room.objects.create(code="SEMINAR ROOM", building="Imada", floor=0)
    response = client.get("/api/v1/buildings")
    assert response.json() == [
        {"building": "Imada", "floors": [0]},
        {"building": "Odense", "floors": [1, 3]},
    ]


def test_search_rooms_public(client, db):
    room = Room.objects.create(
        code="U20", name="Lecture room", building="Odense", floor=1
    )
    Room.objects.create(code="U10", building="Odense", floor=0)
    response = client.get("/api/v1/rooms", {"search": "u2"})
    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "code": "U20",
                "name": "Lecture room",
                "building": "Odense",
                "floor": 1,
                "qr_token": room.qr_token,
            }
        ],
        "count": 1,
    }


def test_search_nothing_found(client, db):
    Room.objects.create(
        code="U20", name="Lecture room", building="Odense", floor=1
    )
    Room.objects.create(code="U10", building="Odense", floor=0)
    response = client.get("/api/v1/rooms", {"search": "u3"})
    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "count": 0,
    }


def test_list_rooms_public_without_search(client, db):
    Room.objects.create(code="U20", building="Odense", floor=1)
    Room.objects.create(code="I1", building="Imada", floor=0)
    response = client.get("/api/v1/rooms")
    assert response.status_code == 200
    assert [r["code"] for r in response.json()["items"]] == ["I1", "U20"]
