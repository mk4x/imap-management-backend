from django.contrib import admin

from .models import Room


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ["code", "name", "building", "floor"]
    list_filter = ["building", "floor"]
    search_fields = ["code", "name"]
    readonly_fields = ["qr_token"]
