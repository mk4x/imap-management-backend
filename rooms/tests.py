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
