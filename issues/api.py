from datetime import datetime

from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja import Field, Router, Schema
from ninja import Status as ResponseStatus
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
def list_issues(
    request: HttpRequest,
    status: Status | None = None,
    building: str | None = None,
):
    issues = Issue.objects.select_related("room")
    if status:
        issues = issues.filter(status=status)
    if building:
        issues = issues.filter(room__building__iexact=building)
    return issues
