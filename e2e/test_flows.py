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
        )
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
        "floor": 1
    }
    response = post(client, "/staff/rooms", data, root)
    assert response.status_code == 201
    return response.json()["id"]


def report(client, qr_token):
    # reports a predefined ticket to a specific qr token
    data = {
        "category": "it_av",
        "description": "outlet doesnt work"
    }
    response = post(client, f"/rooms/{qr_token}/issues", data)
    assert response.status_code == 201
    return response.json()["tracking_token"]

def track(client, tracking_token):
    return client.get(f"{API}/reports/{tracking_token}").json()["status"]

def jpeg():
    # create example image
    buffer = BytesIO()
    Image.new("RGB", (20,10)).save(buffer, format="JPEG")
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


