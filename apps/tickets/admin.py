from django.contrib import admin

from .models import Category, Comment, Location, StatusHistory, Ticket


class StatusHistoryInline(admin.TabularInline):
    model = StatusHistory
    extra = 0
    readonly_fields = ("from_status", "to_status", "actor", "comment", "created_at")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "status", "priority", "applicant", "assignee")
    list_filter = ("status", "priority", "category")
    search_fields = ("title", "description")
    inlines = (StatusHistoryInline,)


admin.site.register([Category, Location, Comment])
