from django.core.files.uploadedfile import SimpleUploadedFile
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from PIL import Image

from accounts.auth import ADMIN_GROUP
from rooms.models import Room

from .models import Issue, Status


@pytest.fixture
def room(db):
    return Room.objects.create(code="U20", building="Odense", floor=1)


@pytest.fixture
def staff(db):
    return User.objects.create_user("worker", password="secret", is_staff=True)


@pytest.fixture
def admin(db):
    user = User.objects.create_user("boss", password="secret", is_staff=True)
    user.groups.add(Group.objects.get(name=ADMIN_GROUP))
    return user


def login(client, username, password):
    return client.post(
        "/api/v1/auth/login",
        {"username": username, "password": password},
        content_type="application/json",
    )


def report(client, token, data):
    return client.post(
        f"/api/v1/rooms/{token}/issues",
        data,
        content_type="application/json",
    )


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_report_issue(client, room):
    data = {"category": "it_av", "description": "Projector is not working"}
    response = report(client, room.qr_token, data)
    assert response.status_code == 201
    assert Issue.objects.get().room == room


def test_report_issue_unknown_room(client, db):
    data = {"category": "it_av", "description": "Projector is not working"}
    response = report(client, "unknown", data)
    assert response.status_code == 404


def test_report_issue_invalid_category(client, room):
    data = {"category": "aliens", "description": "Projector is not working"}
    response = report(client, room.qr_token, data)
    assert response.status_code == 422
    assert not Issue.objects.exists()


def test_list_issues_requires_login(client):
    response = client.get("/api/v1/issues")
    assert response.status_code == 401


def test_list_issues(client, staff):
    token = login(client, staff.username, "secret").json()["access"]
    new_issue = Issue.objects.create(
        room=Room.objects.create(code="U20", building="Odense", floor=1),
        category="it_av",
        description="New issue",
        status=Status.OPEN,
    )
    response = client.get("/api/v1/issues", headers=headers(token))
    assert response.status_code == 200
    assert response.json()["items"][0]["id"] == new_issue.pk


def test_list_issues_filters_by_status(client, staff, room):
    Issue.objects.create(
        room=room, category="it_av", description="Issue 1", status=Status.OPEN
    )
    Issue.objects.create(
        room=room,
        category="it_av",
        description="Issue 2",
        status=Status.RESOLVED,
    )
    token = login(client, staff.username, "secret").json()["access"]
    response = client.get("/api/v1/issues?status=open", headers=headers(token))
    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    assert response.json()["items"][0]["description"] == "Issue 1"


def test_get_issue(client, staff, room):
    issue = Issue.objects.create(
        room=room, category="it_av", description="Issue 1", status=Status.OPEN
    )
    token = login(client, staff.username, "secret").json()["access"]
    response = client.get(f"/api/v1/issues/{issue.pk}", headers=headers(token))
    assert response.status_code == 200
    assert response.json()["description"] == "Issue 1"


def patch_issue(client, issue, data, token):
    return client.patch(
        f"/api/v1/issues/{issue.pk}",
        data,
        content_type="application/json",
        headers=headers(token),
    )


@pytest.fixture
def issue(room):
    return Issue.objects.create(
        room=room,
        category="it_av",
        description="Projector",
        reporter_type="teacher",
    )


def test_patch_status_leaves_other_fields(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = patch_issue(client, issue, {"status": "resolved"}, token)
    assert response.status_code == 200
    issue.refresh_from_db()
    assert issue.status == Status.RESOLVED
    assert issue.reporter_type == "teacher"


def test_patch_assign_and_unassign(client, staff, admin, issue):
    token = login(client, admin.username, "secret").json()["access"]
    response = patch_issue(client, issue, {"assignee_id": staff.pk}, token)
    assert response.status_code == 200
    assert response.json()["assignee"]["username"] == "worker"

    response = patch_issue(client, issue, {"assignee_id": None}, token)
    assert response.status_code == 200
    assert response.json()["assignee"] is None


@pytest.mark.parametrize("make_user", [True, False])
def test_patch_assign_non_staff_rejected(client, admin, issue, make_user):
    token = login(client, admin.username, "secret").json()["access"]
    user_id = User.objects.create_user("student").pk if make_user else 9999
    response = patch_issue(client, issue, {"assignee_id": user_id}, token)
    assert response.status_code == 400
    issue.refresh_from_db()
    assert issue.assignee is None


def test_patch_null_status_rejected(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = patch_issue(client, issue, {"status": None}, token)
    assert response.status_code == 400


def test_patch_unknown_issue_and_no_token(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = client.patch(
        "/api/v1/issues/9999",
        {"status": "resolved"},
        content_type="application/json",
        headers=headers(token),
    )
    assert response.status_code == 404
    response = client.patch(
        f"/api/v1/issues/{issue.pk}",
        {"status": "resolved"},
        content_type="application/json",
    )
    assert response.status_code == 401


def test_issue_includes_room_id_and_reporter(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = client.get(f"/api/v1/issues/{issue.pk}", headers=headers(token))
    body = response.json()
    assert body["room"]["id"] == issue.room.pk
    assert body["reporter_type"] == "teacher"
    assert body["reporter_email"] == ""


def test_track_reported_issue(client, room):
    data = {"category": "it_av", "description": "Projector is not working"}
    token = report(client, room.qr_token, data).json()["tracking_token"]
    response = client.get(f"/api/v1/reports/{token}")
    assert response.status_code == 200
    assert response.json()["status"] == "open"
    assert "description" not in response.json()


def test_track_unknown_token(client, db):
    assert client.get("/api/v1/reports/unknown").status_code == 404


def test_list_issues_mine(client, staff, room):
    mine = Issue.objects.create(
        room=room, category="it_av", description="Mine", assignee=staff
    )
    Issue.objects.create(room=room, category="it_av", description="Other")
    token = login(client, staff.username, "secret").json()["access"]
    response = client.get("/api/v1/issues?mine=true", headers=headers(token))
    assert [i["id"] for i in response.json()["items"]] == [mine.pk]


def test_worker_cannot_assign(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = patch_issue(client, issue, {"assignee_id": staff.pk}, token)
    assert response.status_code == 403
    issue.refresh_from_db()
    assert issue.assignee is None


def test_worker_can_still_change_status(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = patch_issue(client, issue, {"status": "in_progress"}, token)
    assert response.status_code == 200


# helpers for photo
@pytest.fixture
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


def make_photo(image_format="JPEG"):
    exif = Image.Exif()
    MAGIC_PHONE_MAKER_LOCATION_EXIF = 0x010F
    MAGIC_GPS_INFO_LOCATION_EXIF = 0x8825
    # modify exif directly to simulate photo
    exif[MAGIC_PHONE_MAKER_LOCATION_EXIF] = "PhoneMaker"
    exif.get_ifd(MAGIC_GPS_INFO_LOCATION_EXIF)[2] = (55.0, 22.0, 1.0)
    buffer = BytesIO()
    Image.new("RGB", (20,10)).save(buffer, format=image_format, exif=exif)
    return buffer.getvalue()


def upload(client, issue, data, name="photo.jpg"):
    return client.post(
        f"/api/v1/reports/{issue.tracking_token}/photos",
        {"file": SimpleUploadedFile(name, data)}
    )


