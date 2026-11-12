from django.urls import reverse
from rest_framework import serializers

from apps.users.serializers import UserSerializer

from .models import (
    Attachment,
    Category,
    Comment,
    Location,
    StatusHistory,
    Ticket,
    TicketLink,
    TicketStatus,
)


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug", "default_sla_hours", "is_active")


class LocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Location
        fields = ("id", "building", "floor", "zone", "name")


class CommentSerializer(serializers.ModelSerializer):
    author = UserSerializer(read_only=True)

    class Meta:
        model = Comment
        fields = ("id", "ticket", "author", "text", "is_internal", "created_at")
        read_only_fields = ("id", "ticket", "author", "created_at")


class StatusHistorySerializer(serializers.ModelSerializer):
    actor = UserSerializer(read_only=True)

    class Meta:
        model = StatusHistory
        fields = ("id", "from_status", "to_status", "actor", "comment", "created_at")


class AttachmentSerializer(serializers.ModelSerializer):
    uploaded_by = UserSerializer(read_only=True)
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = (
            "id",
            "download_url",
            "kind",
            "uploaded_by",
            "original_name",
            "size",
            "content_type",
            "created_at",
        )
        read_only_fields = fields

    def get_download_url(self, obj):
        return reverse("attachment-download", kwargs={"pk": obj.pk})


class AttachmentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    kind = serializers.ChoiceField(choices=Attachment.Kind.choices, default=Attachment.Kind.EXTRA)


class TicketLinkSerializer(serializers.ModelSerializer):
    """Связь заявок.

    Тема связанной заявки показывается только сотрудникам службы: заявитель
    не должен через связи узнавать содержание чужих обращений.
    """

    target_number = serializers.CharField(source="target.number", read_only=True)
    target_title = serializers.SerializerMethodField()

    class Meta:
        model = TicketLink
        fields = ("id", "target", "target_number", "target_title", "kind", "created_at")

    def get_target_title(self, obj):
        user = self.context.get("request").user if self.context.get("request") else None
        if user and (user.is_staff_role or obj.target.applicant_id == user.id):
            return obj.target.title
        return None


class TicketLinkCreateSerializer(serializers.Serializer):
    target_id = serializers.IntegerField()
    kind = serializers.ChoiceField(choices=TicketLink.Kind.choices)


class TicketListSerializer(serializers.ModelSerializer):
    applicant = UserSerializer(read_only=True)
    assignee = UserSerializer(read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    is_overdue = serializers.BooleanField(read_only=True)
    category_detail = CategorySerializer(source="category", read_only=True)
    location_detail = LocationSerializer(source="location", read_only=True)

    class Meta:
        model = Ticket
        fields = (
            "id",
            "number",
            "title",
            "status",
            "status_display",
            "priority",
            "category",
            "location",
            "applicant",
            "assignee",
            "created_at",
            "due_at",
            "is_overdue",
            "category_detail",
            "location_detail",
        )


class TicketDetailSerializer(TicketListSerializer):
    comments = serializers.SerializerMethodField()
    history = StatusHistorySerializer(many=True, read_only=True)
    attachments = AttachmentSerializer(many=True, read_only=True)
    links = TicketLinkSerializer(source="links_from", many=True, read_only=True)

    class Meta(TicketListSerializer.Meta):
        fields = TicketListSerializer.Meta.fields + (
            "description",
            "resolution",
            "rating",
            "reopen_count",
            "cancel_reason",
            "assigned_at",
            "completed_at",
            "closed_at",
            "updated_at",
            "comments",
            "history",
            "attachments",
            "links",
        )

    def get_comments(self, obj):
        """Служебные комментарии видит только служба АХО.

        Отдельный endpoint /comments/ фильтровал их, а карточка заявки —
        нет, и переписка диспетчера с исполнителем утекала заявителю.
        """
        request = self.context.get("request")
        user = getattr(request, "user", None)
        comments = obj.comments.all()
        if not (user and user.is_authenticated and user.is_staff_role):
            comments = [c for c in comments if not c.is_internal]
        return CommentSerializer(comments, many=True).data


class TicketCreateSerializer(serializers.ModelSerializer):
    """Создание заявки. Автор и статус проставляются сервером, не клиентом."""

    class Meta:
        model = Ticket
        fields = ("id", "title", "description", "priority", "category", "location")

    def validate_title(self, value):
        if len(value.strip()) < 5:
            raise serializers.ValidationError("Тема должна быть не короче 5 символов.")
        return value.strip()

    def validate_category(self, value):
        if value is not None and not value.is_active:
            raise serializers.ValidationError("Категория деактивирована и недоступна.")
        return value

    def validate_location(self, value):
        # Пока Location плоская. Когда появится иерархия корпус-этаж-помещение,
        # здесь будет проверка принадлежности.
        return value


class TicketUpdateSerializer(serializers.ModelSerializer):
    """Редактирование заявки. Смена статуса и исполнителя — только через действия."""

    class Meta:
        model = Ticket
        fields = ("title", "description", "priority", "category", "location")

    def validate_category(self, value):
        if value is not None and not value.is_active:
            raise serializers.ValidationError("Категория деактивирована и недоступна.")
        return value

    def validate_location(self, value):
        return value


# --- тела запросов для действий над заявкой ---


class AssignSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField()


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class CompleteSerializer(serializers.Serializer):
    resolution = serializers.CharField(max_length=2000)


class ConfirmSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class StatusChangeSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=TicketStatus.choices)
    comment = serializers.CharField(max_length=1000, required=False, allow_blank=True)


class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)
