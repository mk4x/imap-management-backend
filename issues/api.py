from datetime import datetime

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja import Status as ResponseStatus
from ninja.pagination import paginate
from pydantic import EmailStr

from accounts.auth import StaffAuth
from rooms.api import RoomOut
from rooms.models import Room

from .models import Category, Issue, ReporterType, Status

router = Router(tags=["issues"])


class IssueIn(Schema):
    category: Category
    description: str = Field(min_length=1, max_length=2000)
    reporter_type: ReporterType = ReporterType.OTHER
    reporter_email: EmailStr | None = None


class IssueCreated(Schema):
    id: int
    status: Status
    created_at: datetime


class IssueOut(Schema):
    id: int
    category: Category
    description: str
    status: Status
    room: RoomOut
    created_at: datetime
    updated_at: datetime


@router.post("/rooms/{token}/issues", response={201: IssueCreated})
def report_issue(request: HttpRequest, token: str, payload: IssueIn):
    room = get_object_or_404(Room, qr_token=token)
    issue = Issue.objects.create(
        room=room, **payload.model_dump(exclude_none=True)
    )
    return ResponseStatus(201, issue)


@router.get("/issues", response=list[IssueOut], auth=StaffAuth())
@paginate
def list_issues(
    request: HttpRequest,
    status: Status | None = None,
    building: str | None = None,
    room: str | None = None,
    category: Category | None = None,
    assignee: str | None = None,
    reporter_type: ReporterType | None = None,
    created_after: datetime | None = None,
    reporter_email: EmailStr | None = None,
):
    issues = Issue.objects.select_related("room")
    if status:
        issues = issues.filter(status=status)
    if building:
        issues = issues.filter(room__building__iexact=building)
    if room:
        issues = issues.filter(room__code__iexact=room)
    if category:
        issues = issues.filter(category=category)
    if assignee:
        issues = issues.filter(assignee__username__iexact=assignee)
    if reporter_type:
        issues = issues.filter(reporter_type=reporter_type)
    if created_after:
        issues = issues.filter(created_at__gte=created_after)
    if reporter_email:
        issues = issues.filter(reporter_email=reporter_email)
    return issues


@router.get("/issues/{issue_id}", response=IssueOut, auth=StaffAuth())
def get_issue(request: HttpRequest, issue_id: int):
    issue = get_object_or_404(Issue.objects.select_related("room"), pk=issue_id)
    return issue



