from io import BytesIO

import qrcode
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError, Q
from django.db.models.functions import Length
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja import Status as ResponseStatus
from ninja.errors import HttpError
from ninja.pagination import paginate

from accounts.auth import StaffAuth, SuperuserAuth

from .models import Room

router = Router(tags=["rooms"])


class RoomOut(Schema):
    code: str
    name: str
    building: str
    floor: int


class BuildingOut(Schema):
    building: str
    floors: list[int]


class StaffRoomOut(RoomOut):
    id: int


class RoomIn(Schema):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field("", max_length=100)
    building: str = Field(min_length=1, max_length=100)
    floor: int


class RoomPatch(Schema):
    code: str | None = Field(None, min_length=1, max_length=20)
    name: str | None = Field(None, max_length=100)
    building: str | None = Field(None, min_length=1, max_length=100)
    floor: int | None = None


class RoomSearchOut(RoomOut):
    qr_token: str


def save_room(room: Room) -> None:
    # atomic() keeps the failed INSERT/UPDATE from breaking the transaction
    try:
        with transaction.atomic():
            room.save()
    except IntegrityError as error:
        raise HttpError(409, "A room with this code already exists") from error


def search_rooms(search: str | None, building: str | None):
    rooms = Room.objects.all()
    if search:
        rooms = rooms.filter(
            Q(code__icontains=search) | Q(name__icontains=search)
        )
    if building:
        rooms = rooms.filter(building__iexact=building)
    # shorter codes first, so D2 comes before D10
    return rooms.order_by("building", Length("code"), "code")


@router.get("/rooms", response=list[RoomSearchOut])
@paginate
def search_public_rooms(
    request: HttpRequest,
    search: str | None = None,
    building: str | None = None,
):
    return search_rooms(search, building)


@router.get("/rooms/{token}", response=RoomOut)
def get_room(request: HttpRequest, token: str):
    return get_object_or_404(Room, qr_token=token)


@router.get("/staff/rooms", response=list[StaffRoomOut], auth=StaffAuth())
@paginate
def list_rooms(
    request: HttpRequest,
    search: str | None = None,
    building: str | None = None,
):
    return search_rooms(search, building)


@router.post("/staff/rooms", response={201: StaffRoomOut}, auth=SuperuserAuth())
def create_room(request: HttpRequest, payload: RoomIn):
    room = Room(**payload.model_dump())
    save_room(room)
    return ResponseStatus(201, room)


@router.patch(
    "/staff/rooms/{room_id}", response=StaffRoomOut, auth=SuperuserAuth()
)
def update_room(request: HttpRequest, room_id: int, payload: RoomPatch):
    room = get_object_or_404(Room, pk=room_id)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is None:
            raise HttpError(400, f"{field} cannot be null")
        setattr(room, field, value)
    save_room(room)
    return room


@router.delete(
    "/staff/rooms/{room_id}", response={204: None}, auth=SuperuserAuth()
)
def delete_room(request: HttpRequest, room_id: int):
    room = get_object_or_404(Room, pk=room_id)
    try:
        room.delete()
    except ProtectedError as error:
        raise HttpError(409, "Room has issues and cannot be deleted") from error
    return ResponseStatus(204, None)


@router.get("/staff/rooms/{room_id}/qr", auth=StaffAuth())
def room_qr(request: HttpRequest, room_id: int):
    room = get_object_or_404(Room, pk=room_id)
    url = f"{settings.FRONTEND_URL.rstrip('/')}/report/{room.qr_token}"
    image = BytesIO()
    qrcode.make(url).save(image)
    response = HttpResponse(image.getvalue(), content_type="image/png")
    response["Content-Disposition"] = f'inline; filename="{room.code}.png"'
    return response


@router.get("/buildings", response=list[BuildingOut])
def list_buildings(request: HttpRequest):
    floors: dict[str, list[int]] = {}
    pairs = (
        Room.objects.order_by("building", "floor")
        .values_list("building", "floor")
        .distinct()
    )
    for building, floor in pairs:
        floors.setdefault(building, []).append(floor)
    return [{"building": b, "floors": f} for b, f in floors.items()]
