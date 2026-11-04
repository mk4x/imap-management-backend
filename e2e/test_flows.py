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
        "other": User.objects.create_uer(
            "other", password="secret", is_staff=True
        )
    }

