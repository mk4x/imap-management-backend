from io import BytesIO

import pytest
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.auth import ADMIN_GROUP

API = "/api/v1"


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def users(db):
    # must do it outside, since we cannot attach to group on creation
    boss = User.objects.create_user("boss", password="secret", is_staff=True)
    boss.groups.add(Group.objects.get(name=ADMIN_GROUP))
    return {
        "root": User.objects.create_superuser(
            "root", password="secret", email="root@root.com"
        ),
        "boss": boss,
        "worker": User.objects.create_user(
            "worker", password="secret", is_staff=True
        ),
        "other": User.objects.create_user(
            "other", password="secret", is_staff=True
        ),
    }


def login(client, username):
    response = client.post(
        f"{API}/auth/login",
        {"username": username, "password": "secret"},
        content_type="application/json",
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access']}"}


def post(client, path, data, headers=None):
    return client.post(
        API + path, data, content_type="application/json", headers=headers
    )


def patch(client, path, data, headers=None):
    return client.patch(
        API + path, data, content_type="application/json", headers=headers
    )


def create_room(client):
    #  a room where a qr code would reside in
    root = login(client, "root")
    data = {
        "code": "U47",
        "name": "Lecture Room",
        "building": "Main",
        "floor": 1,
    }
    response = post(client, "/staff/rooms", data, root)
    assert response.status_code == 201
    return response.json()["id"]


def report(client, qr_token):
    # reports a predefined ticket to a specific qr token
    data = {
        "category": "it_av",
        "subject": "outlet not working",
        "description": "hi, the outlet in this roomm does not work and my pc"
        + "couldnt charge during the lecture",
    }
    response = post(client, f"/rooms/{qr_token}/issues", data)
    assert response.status_code == 201
    return response.json()["tracking_token"]


def track(client, tracking_token):
    return client.get(f"{API}/reports/{tracking_token}").json()["status"]


def jpeg():
    # create example image
    buffer = BytesIO()
    Image.new("RGB", (20, 10)).save(buffer, format="JPEG")
    return buffer.getvalue()


"""
plan for e2e #1

superuser will create a room and staff will print the qr code as an image
then a student will find the room by name by searching for it
he/she will then report it with a photo
worker finds this reported issue, and claims it
he will look at the photo attached and the text
he resolves the issue
"""


def test_report_until_resolved(client, users):
    worker = login(client, "worker")

    # superuser creates the room, staff prints the QR code
    room_id = create_room(client)
    qr = client.get(f"{API}/staff/rooms/{room_id}/qr", headers=worker)
    assert qr["Content-Type"] == "image/png"

    # student finds the room by name and reports with a photo
    rooms = client.get(f"{API}/rooms?search=lecture").json()["items"]
    qr_token = rooms[0]["qr_token"]
    assert client.get(f"{API}/rooms/{qr_token}").json()["code"] == "U47"
    tracking = report(client, qr_token)
    photo = SimpleUploadedFile("photo.jpg", jpeg())
    response = client.post(f"{API}/reports/{tracking}/photos", {"file": photo})
    assert response.status_code == 201
    assert track(client, tracking) == "open"

    # worker finds the open issue and claims it
    issues = client.get(f"{API}/issues?status=open", headers=worker).json()
    issue = issues["items"][0]
    assert issue["room"]["id"] == room_id
    response = client.post(f"{API}/issues/{issue['id']}/claim", headers=worker)
    assert response.status_code == 200
    assert track(client, tracking) == "in_progress"

    # worker looks at the photo and resolves the issue
    photo_url = f"{API}/issues/{issue['id']}/photos/{issue['photos'][0]['id']}"
    response = client.get(photo_url, headers=worker)
    assert response.status_code == 200
    assert response.getvalue()
    data = {"status": "resolved"}
    response = patch(client, f"/issues/{issue['id']}", data, worker)
    assert response.status_code == 200
    assert track(client, tracking) == "resolved"
    issues = client.get(f"{API}/issues?status=open", headers=worker).json()
    assert issues["count"] == 0


"""
e2e test #2
NOTE: assigning means letting another person grab the case while claiming it is
a self done thing done by the worker

plan:
create a room, put a report for that room
let the worker try to self assign the issue
let the boss try to assign the issue to the worker
search up all the issues that are "mine" from the worker perspective
let another worker try to claim it now that
"""


def test_admin_assigns_issue(client, users):
    create_room(client)
    rooms = client.get(f"{API}/rooms?search=U47").json()["items"]
    report(client, rooms[0]["qr_token"])

    boss = login(client, "boss")
    worker = login(client, "worker")
    other = login(client, "other")
    issues = client.get(f"{API}/issues", headers=boss).json()["items"]
    issue_id = issues[0]["id"]
    path = f"/issues/{issue_id}"
    data = {"assignee_id": users["worker"].pk}

    # only admins can assign
    assert patch(client, path, data, worker).status_code == 403
    assert patch(client, path, data, boss).status_code == 200

    mine = client.get(f"{API}/issues?mine=true", headers=worker).json()
    assert [i["id"] for i in mine["items"]] == [issue_id]

    # the issue is taken, so only the assignee can claim it
    assert client.post(f"{API}{path}/claim", headers=other).status_code == 409
    assert client.post(f"{API}{path}/claim", headers=worker).status_code == 200
