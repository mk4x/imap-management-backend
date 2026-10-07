from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Router, Schema

from .models import Room

router = Router(tags=["rooms"])


class RoomOut(Schema):
    code: str
    name: str
    building: str
    floor: int


@router.get("/rooms/{token}", response=RoomOut)
def get_room(request: HttpRequest, token: str):
    return get_object_or_404(Room, qr_token=token)
