from rest_framework import serializers

from .models import Notification, NotificationPreference


class NotificationSerializer(serializers.ModelSerializer):
    ticket_number = serializers.CharField(source="ticket.number", read_only=True)
    type_display = serializers.CharField(source="get_type_display", read_only=True)

    class Meta:
        model = Notification
        fields = (
            "id",
            "type",
            "type_display",
            "title",
            "body",
            "ticket",
            "ticket_number",
            "is_read",
            "created_at",
            "read_at",
        )
        read_only_fields = fields


class NotificationPreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ("email", "quiet_mode", "quiet_start", "quiet_end")

    def validate(self, attrs):
        quiet = attrs.get("quiet_mode", getattr(self.instance, "quiet_mode", False))
        start = attrs.get("quiet_start", getattr(self.instance, "quiet_start", None))
        end = attrs.get("quiet_end", getattr(self.instance, "quiet_end", None))
        if quiet and not (start and end):
            raise serializers.ValidationError(
                {"quiet_mode": "Для тихого режима укажите интервал quiet_start и quiet_end."}
            )
        return attrs
