from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.auth import ADMIN_GROUP
from rooms.models import Room

from .models import Issue, IssuePhoto, Status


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
    data = {
        "category": "it_av",
        "subject": "Projector",
        "description": "Projector is not working",
    }
    response = report(client, room.qr_token, data)
    assert response.status_code == 201
    assert Issue.objects.get().room == room


def test_report_issue_unknown_room(client, db):
    data = {
        "category": "it_av",
        "subject": "Projector",
        "description": "Projector is not working",
    }
    response = report(client, "unknown", data)
    assert response.status_code == 404


def test_report_issue_invalid_category(client, room):
    data = {
        "category": "aliens",
        "subject": "Projector",
        "description": "Projector is not working",
    }
    response = report(client, room.qr_token, data)
    assert response.status_code == 422
    assert not Issue.objects.exists()


def test_report_description_max_2000(client, room):
    data = {"category": "it_av", "subject": "a", "description": "a" * 2000}
    assert report(client, room.qr_token, data).status_code == 201
    data["description"] = "a" * 2001
    assert report(client, room.qr_token, data).status_code == 422


def test_report_requires_subject(client, room):
    data = {"category": "it_av", "description": "Projector is not working"}
    assert report(client, room.qr_token, data).status_code == 422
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
        subject="Projector",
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
    data = {
        "category": "it_av",
        "subject": "Projector",
        "description": "Projector is not working",
    }
    token = report(client, room.qr_token, data).json()["tracking_token"]
    response = client.get(f"/api/v1/reports/{token}")
    assert response.status_code == 200
    assert response.json()["status"] == "open"
    assert response.json()["subject"] == "Projector"
    assert "description" not in response.json()


def test_track_unknown_token(client, db):
    assert client.get("/api/v1/reports/unknown").status_code == 404


def test_map_shows_only_active_issues_without_details(client, room):
    # one issue per status, only open and in_progress should be on the map
    # filtered by the get /api/v1/map/issues
    for status in Status:
        Issue.objects.create(
            room=room,
            category="it_av",
            subject="Projector",
            description="It makes a weird noise",
            status=status,
            reporter_email="imverysensitive@student.sdu.dk",
        )
    response = client.get("/api/v1/map/issues")
    assert response.status_code == 200
    room_test = {"code": "U20", "name": "", "building": "Odense", "floor": 1}
    shown = {"category": "it_av", "subject": "Projector", "room": room_test}
    # assure the sensitive email and description are not in here
    assert sorted(response.json(), key=lambda i: i["status"]) == [
        {**shown, "status": "in_progress"},
        {**shown, "status": "open"},
    ]


def test_map_filters_on_building(client, room):
    other = Room.objects.create(code="SEMINAR ROOM", building="Imada", floor=0)
    Issue.objects.create(room=room, category="it_av", description="A")
    Issue.objects.create(room=other, category="cleaning", description="B")
    response = client.get("/api/v1/map/issues", {"building": "imada"})
    assert [i["room"]["code"] for i in response.json()] == ["SEMINAR ROOM"]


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
    Image.new("RGB", (20, 10)).save(buffer, format=image_format, exif=exif)
    return buffer.getvalue()


def upload(client, issue, data, name="photo.jpg"):
    return client.post(
        f"/api/v1/reports/{issue.tracking_token}/photos",
        {"file": SimpleUploadedFile(name, data)},
    )


def test_upload_removes_exif(client, issue, media):
    assert upload(client, issue, make_photo()).status_code == 201
    photo = IssuePhoto.objects.get(issue=issue)
    with photo.image.open("rb") as file:
        assert len(Image.open(file).getexif()) == 0


def test_upload_png(client, issue, media):
    response = upload(client, issue, make_photo("PNG"), "photo.png")
    assert response.status_code == 201


def test_upload_at_most_three_photos(client, issue, media):
    for _ in range(3):
        assert upload(client, issue, make_photo()).status_code == 201
    assert upload(client, issue, make_photo()).status_code == 400


def test_upload_too_large(client, issue, media):
    data = b"0" * (10 * 1024 * 1024 + 1)
    assert upload(client, issue, data).status_code == 413


def test_upload_not_an_image(client, issue, media):
    assert upload(client, issue, b"hello").status_code == 400
    assert not IssuePhoto.objects.exists()


def test_photo_only_for_staff(client, staff, issue, media):
    upload(client, issue, make_photo())
    photo = IssuePhoto.objects.get(issue=issue)
    url = f"/api/v1/issues/{issue.pk}/photos/{photo.pk}"
    assert client.get(url).status_code == 401

    token = login(client, staff.username, "secret").json()["access"]
    response = client.get(url, headers=headers(token))
    assert response.status_code == 200
    assert response["Content-Type"] == "image/jpeg"
    assert response.getvalue()

    response = client.get(f"/api/v1/issues/{issue.pk}", headers=headers(token))
    assert response.json()["photos"][0]["id"] == photo.pk


# claim issue tests
def claim(client, issue, token):
    return client.post(
        f"/api/v1/issues/{issue.pk}/claim", headers=headers(token)
    )


def test_claim_issue(client, staff, issue):
    token = login(client, staff.username, "secret").json()["access"]
    response = claim(client, issue, token)
    assert response.status_code == 200
    assert response.json()["status"] == "in_progress"
    assert response.json()["assignee"]["id"] == staff.pk


def test_claim_already_claimed(client, staff, admin, issue):
    issue.assignee = admin
    issue.status = Status.IN_PROGRESS
    issue.save()
    token = login(client, staff.username, "secret").json()["access"]
    assert claim(client, issue, token).status_code == 409
    issue.refresh_from_db()
    assert issue.assignee == admin


def test_claim_issue_assigned_to_me(client, staff, issue):
    issue.assignee = staff
    issue.save()
    token = login(client, staff.username, "secret").json()["access"]
    assert claim(client, issue, token).status_code == 200


def test_claim_resolved_issue(client, staff, issue):
    issue.status = Status.RESOLVED
    issue.save()
    token = login(client, staff.username, "secret").json()["access"]
    assert claim(client, issue, token).status_code == 409


# issue event tests
def reported_issue(client, room):
    data = {
        "category": "it_av",
        "subject": "Projector",
        "description": "Projector is not working",
    }
    response = report(client, room.qr_token, data)
    return Issue.objects.get(pk=response.json()["id"])


def staff_token(client, staff):
    return login(client, staff.username, "secret").json()["access"]


def events(client, issue, token):
    response = client.get(f"/api/v1/issues/{issue.pk}", headers=headers(token))
    assert response.status_code == 200
    return response.json()["events"]


def test_detail_shows_whole_history_in_order(client, staff, room):
    issue = reported_issue(client, room)
    token = staff_token(client, staff)
    claim(client, issue, token)
    client.post(
        f"/api/v1/issues/{issue.pk}/notes",
        {"note": "Need a ladder"},
        content_type="application/json",
        headers=headers(token),
    )
    patch_issue(client, issue, {"status": "resolved"}, token)

    history = events(client, issue, token)
    kinds = [event["kind"] for event in history]
    assert kinds == ["reported", "status", "assignee", "note", "status"]
    assert history[0]["actor"] is None
    assert history[3]["note"] == "Need a ladder"


def test_reporter_sees_status_change_but_not_history(client, staff, room):
    issue = reported_issue(client, room)
    token = staff_token(client, staff)
    tracking_url = f"/api/v1/reports/{issue.tracking_token}"
    assert client.get(tracking_url).json()["status"] == "open"

    data = {"status": "resolved", "note": "Replaced the bulb"}
    assert patch_issue(client, issue, data, token).status_code == 200

    tracked = client.get(tracking_url).json()
    assert tracked["status"] == "resolved"
    assert "events" not in tracked
    change = events(client, issue, token)[-1]
    assert change["kind"] == "status"
    assert change["actor"]["username"] == staff.username
    assert (change["old_value"], change["new_value"]) == ("open", "resolved")
    assert change["note"] == "Replaced the bulb"


def test_claim_moves_status_and_assignee(client, staff, room):
    issue = reported_issue(client, room)
    token = staff_token(client, staff)
    claim(client, issue, token)

    _, status, assignee = events(client, issue, token)
    assert status["kind"] == "status"
    assert (status["old_value"], status["new_value"]) == ("open", "in_progress")
    assert assignee["kind"] == "assignee"
    assert (assignee["old_value"], assignee["new_value"]) == (
        "",
        staff.username,
    )


def test_events_log_newest_first(client, staff, room):
    issue = reported_issue(client, room)
    token = staff_token(client, staff)
    claim(client, issue, token)

    response = client.get("/api/v1/events?limit=1", headers=headers(token))
    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 3
    newest = data["items"][0]
    assert newest["kind"] == "assignee"
    assert (newest["issue_id"], newest["room"]) == (issue.pk, "U20")


def test_reject_without_note_changes_nothing(client, staff, room):
    issue = reported_issue(client, room)
    token = staff_token(client, staff)

    response = patch_issue(client, issue, {"status": "rejected"}, token)
    assert response.status_code == 400
    assert len(events(client, issue, token)) == 1

    data = {"status": "rejected", "note": "Spam"}
    assert patch_issue(client, issue, data, token).status_code == 200
    rejection = events(client, issue, token)[-1]
    assert rejection["new_value"] == "rejected"
    assert rejection["note"] == "Spam"
