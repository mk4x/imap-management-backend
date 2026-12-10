from datetime import datetime
from typing import Annotated, cast

from django.contrib.auth.models import User
from django.db import transaction
from django.http import FileResponse, HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, File, Query, Router, Schema, UploadedFile
from ninja import Status as ResponseStatus
from ninja.errors import HttpError
from ninja.pagination import paginate
from pydantic import EmailStr, StringConstraints

from accounts.auth import StaffAuth, get_staff_user, is_admin
from issues.photos import MAX_PHOTO_SIZE, MAX_PHOTOS, clean_photo
from rooms.api import RoomOut, StaffRoomOut
from rooms.models import Room

from .models import (
    Category,
    EventKind,
    Issue,
    IssueEvent,
    IssuePhoto,
    ReporterType,
    Status,
)

router = Router(tags=["issues"])

NoteText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
]


class IssueIn(Schema):
    category: Category
    subject: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2000)
    reporter_type: ReporterType = ReporterType.OTHER
    reporter_email: EmailStr | None = None


class IssueCreated(Schema):
    id: int
    status: Status
    created_at: datetime
    tracking_token: str


class StaffOut(Schema):
    id: int
    username: str


class PhotoOut(Schema):
    id: int
    created_at: datetime


class IssueOut(Schema):
    id: int
    category: Category
    subject: str
    description: str
    status: Status
    room: StaffRoomOut
    assignee: StaffOut | None
    reporter_type: ReporterType
    reporter_email: str
    photos: list[PhotoOut]
    created_at: datetime
    updated_at: datetime


class EventOut(Schema):
    id: int
    kind: EventKind
    actor: StaffOut | None
    old_value: str
    new_value: str
    note: str
    created_at: datetime


class LogEventOut(EventOut):
    # add these so in a list of many issues, can identify them
    issue_id: int
    room: str

    @staticmethod
    def resolve_room(event: IssueEvent) -> str:
        return event.issue.room.code


class IssueDetailOut(IssueOut):
    events: list[EventOut]


class IssueStatusOut(Schema):
    id: int
    category: Category
    subject: str
    status: Status
    room: RoomOut
    created_at: datetime
    updated_at: datetime


# subject is public on purpose (FR-19), description and reporter are not
class MapIssueOut(Schema):
    category: Category
    subject: str
    status: Status
    room: RoomOut


class IssueUpdate(Schema):
    category: Category | None = None
    subject: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, min_length=1, max_length=2000)
    status: Status | None = None
    assignee_id: int | None = None
    reporter_type: ReporterType | None = None
    reporter_email: EmailStr | None = None
    note: NoteText | None = None


class NoteIn(Schema):
    note: NoteText


def username(user: User | None) -> str:
    return user.username if user else ""


def log_changes(
    issue: Issue,
    user: User,
    old_status: str,
    old_assignee: User | None,
    note: str = "",
) -> None:
    if issue.status != old_status:
        IssueEvent.objects.create(
            issue=issue,
            actor=user,
            kind=EventKind.STATUS,
            old_value=old_status,
            new_value=issue.status,
            note=note,
        )
    elif note:
        IssueEvent.objects.create(
            issue=issue, actor=user, kind=EventKind.NOTE, note=note
        )
    if issue.assignee != old_assignee:
        IssueEvent.objects.create(
            issue=issue,
            actor=user,
            kind=EventKind.ASSIGNEE,
            old_value=username(old_assignee),
            new_value=username(issue.assignee),
        )


@router.post("/rooms/{token}/issues", response={201: IssueCreated})
@transaction.atomic
def report_issue(request: HttpRequest, token: str, payload: IssueIn):
    room = get_object_or_404(Room, qr_token=token)
    issue = Issue.objects.create(
        room=room, **payload.model_dump(exclude_none=True)
    )
    IssueEvent.objects.create(issue=issue, kind=EventKind.REPORTED)
    return ResponseStatus(201, issue)


@router.get("/issues", response=list[IssueOut], auth=StaffAuth())
@paginate
def list_issues(
    request: HttpRequest,
    # repeat it to get more than one, ?status=open&status=in_progress
    status: Query[list[Status] | None] = None,
    building: str | None = None,
    room: str | None = None,
    category: Category | None = None,
    assignee: str | None = None,
    mine: bool = False,
    reporter_type: ReporterType | None = None,
    created_after: datetime | None = None,
    reporter_email: EmailStr | None = None,
):
    issues = Issue.objects.select_related("room", "assignee").prefetch_related(
        "photos"
    )  # prefetch so that we do less queries

    if status:
        issues = issues.filter(status__in=status)
    if building:
        issues = issues.filter(room__building__iexact=building)
    if room:
        issues = issues.filter(room__code__iexact=room)
    if category:
        issues = issues.filter(category=category)
    if assignee:
        issues = issues.filter(assignee__username__iexact=assignee)
    if mine:
        issues = issues.filter(assignee=request.user)
    if reporter_type:
        issues = issues.filter(reporter_type=reporter_type)
    if created_after:
        issues = issues.filter(created_at__gte=created_after)
    if reporter_email:
        issues = issues.filter(reporter_email=reporter_email)
    return issues


@router.get("/events", response=list[LogEventOut], auth=StaffAuth())
@paginate
def list_events(request: HttpRequest):
    # newest first for the log on the admin page
    return IssueEvent.objects.select_related("actor", "issue__room").order_by(
        "-created_at", "-id"
    )


@router.get("/issues/{issue_id}", response=IssueDetailOut, auth=StaffAuth())
def get_issue(request: HttpRequest, issue_id: int):
    issue = get_object_or_404(
        Issue.objects.select_related("room", "assignee").prefetch_related(
            "photos", "events__actor"
        ),
        pk=issue_id,
    )
    return issue


@router.patch("/issues/{issue_id}", response=IssueOut, auth=StaffAuth())
@transaction.atomic
def update_issue(request: HttpRequest, issue_id: int, payload: IssueUpdate):
    # locked so two updates at once can't log the wrong old values
    issue = get_object_or_404(Issue.objects.select_for_update(), pk=issue_id)
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is None and field != "assignee_id":
            raise HttpError(400, f"{field} cannot be null")
    note = data.pop("note", "")

    user = cast(User, request.user)
    if "assignee_id" in data and not is_admin(user):
        raise HttpError(403, "Only admins can assign issues")

    assignee_id = data.get("assignee_id")
    if assignee_id is not None and get_staff_user(assignee_id) is None:
        raise HttpError(400, "Assignee must be a staff user")

    if data.get("status") == Status.REJECTED and not note:
        raise HttpError(400, "A note is required to reject an issue")

    old_status, old_assignee = issue.status, issue.assignee
    for field, value in data.items():
        setattr(issue, field, value)
    # unassigning an in progress issue makes it open again, so it can be claimed
    if issue.assignee is None and issue.status == Status.IN_PROGRESS:
        issue.status = Status.OPEN
    issue.save()
    issue.refresh_from_db()
    log_changes(issue, user, old_status, old_assignee, note)
    return issue


@router.post(
    "/issues/{issue_id}/notes", response={201: EventOut}, auth=StaffAuth()
)
def add_note(request: HttpRequest, issue_id: int, payload: NoteIn):
    issue = get_object_or_404(Issue, pk=issue_id)
    event = IssueEvent.objects.create(
        issue=issue,
        actor=cast(User, request.user),
        kind=EventKind.NOTE,
        note=payload.note,
    )
    return ResponseStatus(201, event)


@router.get("/reports/{token}", response=IssueStatusOut)
def track_issue(request: HttpRequest, token: str):
    return get_object_or_404(
        Issue.objects.select_related("room"), tracking_token=token
    )


@router.get("/map/issues", response=list[MapIssueOut])
def map_issues(
    request: HttpRequest,
    building: str | None = None,
    floor: int | None = None,
    room: str | None = None,
    # repeat it to get more than one, ?status=open&status=in_progress
    status: Query[list[Status] | None] = None,
):
    # public, so only category, status and room are sent
    # only get the open and in progress tickets to avoid clutter
    issues = Issue.objects.select_related("room").filter(
        status__in=[Status.OPEN, Status.IN_PROGRESS]
    )
    if building:
        issues = issues.filter(room__building__iexact=building)
    if floor is not None:  # account for 0
        issues = issues.filter(room__floor=floor)
    if room:
        issues = issues.filter(room__code__iexact=room)
    if status:
        # stays inside open and in progress, closed tickets are never public
        issues = issues.filter(status__in=status)
    return issues


@router.post("/reports/{token}/photos", response={201: PhotoOut})
def upload_photo(request: HttpRequest, token: str, file: File[UploadedFile]):
    issue = get_object_or_404(Issue, tracking_token=token)
    if IssuePhoto.objects.filter(issue=issue).count() >= MAX_PHOTOS:
        raise HttpError(400, f"At most {MAX_PHOTOS} photos")
    data = file.read()
    if len(data) > MAX_PHOTO_SIZE:
        raise HttpError(413, "Photo is larger than 10 MB")
    try:
        image = clean_photo(data)
    except ValueError as error:
        raise HttpError(400, str(error)) from error
    photo = IssuePhoto.objects.create(issue=issue, image=image)
    return ResponseStatus(201, photo)


@router.get("/issues/{issue_id}/photos/{photo_id}", auth=StaffAuth())
def get_photo(request: HttpRequest, issue_id: int, photo_id: int):
    photo = get_object_or_404(IssuePhoto, pk=photo_id, issue_id=issue_id)
    return FileResponse(photo.image.open("rb"))


@router.post("/issues/{issue_id}/claim", response=IssueOut, auth=StaffAuth())
def claim_issue(request: HttpRequest, issue_id: int):
    user = cast(User, request.user)
    with transaction.atomic():
        issue = get_object_or_404(
            Issue.objects.select_for_update(), pk=issue_id
        )
        if issue.status != Status.OPEN:
            raise HttpError(409, "issue not open")
        if issue.assignee is not None and issue.assignee != user:
            raise HttpError(409, "issue already claimed")
        old_status, old_assignee = issue.status, issue.assignee
        issue.assignee = user
        issue.status = Status.IN_PROGRESS
        issue.save()
        log_changes(issue, user, old_status, old_assignee)
    return issue
