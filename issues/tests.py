import pytest

from rooms.models import Room

from .models import Issue


@pytest.fixture
def room(db):
    return Room.objects.create(code="U20", building="Odense", floor=1)


def report(client, token, data):
    return client.post(
        f"/api/v1/rooms/{token}/issues",
        data,
        content_type="application/json",
    )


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
