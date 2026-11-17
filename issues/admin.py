from django.contrib import admin

from .models import Issue


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "room",
        "subject",
        "category",
        "status",
        "assignee",
        "created_at",
    ]
    list_filter = ["status", "category", "room__building"]
    search_fields = ["subject", "description", "room__code"]
    readonly_fields = ["created_at", "updated_at"]
