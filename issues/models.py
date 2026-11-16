import secrets

from django.conf import settings
from django.db import models

from rooms.models import Room


def generate_tracking_token() -> str:
    return secrets.token_urlsafe(16)


class Category(models.TextChoices):
    MISSING_EQUIPMENT = "missing_equipment", "Missing equipment"
    BROKEN_EQUIPMENT = "broken_equipment", "Broken equipment"
    IT_AV = "it_av", "IT/AV"
    CLEANING = "cleaning", "Cleaning"
    OTHER = "other", "Other"


class Status(models.TextChoices):
    OPEN = "open", "Open"
    IN_PROGRESS = "in_progress", "In progress"
    RESOLVED = "resolved", "Resolved"
    REJECTED = "rejected", "Rejected"


class EventKind(models.TextChoices):
    REPORTED = "reported", "Reported"
    STATUS = "status", "Status changed"
    ASSIGNEE = "assignee", "Assignee changed"
    NOTE = "note", "Note"


class ReporterType(models.TextChoices):
    STUDENT = "student", "Student"
    TEACHER = "teacher", "Teacher"
    OTHER = "other", "Other"


class Issue(models.Model):
    room = models.ForeignKey(
        Room, on_delete=models.PROTECT, related_name="issues"
    )
    category = models.CharField(max_length=20, choices=Category.choices)
    subject = models.CharField(max_length=100)
    description = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN
    )
    reporter_type = models.CharField(
        max_length=20,
        choices=ReporterType.choices,
        default=ReporterType.OTHER,
    )
    reporter_email = models.EmailField(blank=True)
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_issues",
        limit_choices_to={"is_staff": True},
    )
    tracking_token = models.CharField(
        max_length=32,
        unique=True,
        default=generate_tracking_token,
        editable=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.room}: {self.category}"


class IssuePhoto(models.Model):
    issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="photos"
    )
    image = models.ImageField(upload_to="issue_photos/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return "photo"


class IssueEvent(models.Model):
    issue = models.ForeignKey(
        Issue, on_delete=models.CASCADE, related_name="events"
    )
    # empty for the anonymous reporter
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issue_events",
    )
    kind = models.CharField(max_length=20, choices=EventKind.choices)
    old_value = models.CharField(max_length=150, blank=True)
    new_value = models.CharField(max_length=150, blank=True)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.kind}"
