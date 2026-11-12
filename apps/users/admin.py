from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import ConsentAcceptance, ConsentVersion, Role, User


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("code", "name")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "full_name", "status", "is_active")
    list_filter = ("status", "roles")
    ordering = ("email",)
    filter_horizontal = ("roles", "groups", "user_permissions")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Help-desk",
            {
                "fields": (
                    "full_name",
                    "phone",
                    "telegram_chat_id",
                    "status",
                    "roles",
                    "approved_at",
                    "approved_by",
                )
            },
        ),
    )


@admin.register(ConsentVersion)
class ConsentVersionAdmin(admin.ModelAdmin):
    list_display = ("version", "effective_at", "is_active")


@admin.register(ConsentAcceptance)
class ConsentAcceptanceAdmin(admin.ModelAdmin):
    list_display = ("user", "consent_version", "accepted_at")
