from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.permissions import IsApprovedUser

from .models import Notification, NotificationPreference
from .serializers import NotificationPreferenceSerializer, NotificationSerializer


@extend_schema_view(
    list=extend_schema(tags=["notifications"]),
    retrieve=extend_schema(tags=["notifications"]),
)
class NotificationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    """Уведомления текущего пользователя. Чужие не видны никому, включая админа."""

    serializer_class = NotificationSerializer
    permission_classes = (IsApprovedUser,)
    filterset_fields = ("is_read", "type", "ticket")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            # генератор схемы дёргает queryset без пользователя
            return Notification.objects.none()
        return Notification.objects.filter(recipient=self.request.user).select_related("ticket")

    @extend_schema(tags=["notifications"], responses={200: None})
    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        return Response({"unread": self.get_queryset().filter(is_read=False).count()})

    @extend_schema(tags=["notifications"], request=None, responses=NotificationSerializer)
    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save(update_fields=["is_read", "read_at"])
        return Response(NotificationSerializer(notification).data)

    @extend_schema(tags=["notifications"], request=None, responses={200: None})
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        updated = (
            self.get_queryset().filter(is_read=False).update(is_read=True, read_at=timezone.now())
        )
        return Response({"marked_read": updated})


@extend_schema(tags=["notifications"])
class NotificationPreferenceView(APIView):
    """Настройки доставки уведомлений текущего пользователя."""

    permission_classes = (IsApprovedUser,)

    def _get_object(self, request):
        preference, _ = NotificationPreference.objects.get_or_create(user=request.user)
        return preference

    @extend_schema(responses=NotificationPreferenceSerializer)
    def get(self, request):
        return Response(NotificationPreferenceSerializer(self._get_object(request)).data)

    @extend_schema(
        request=NotificationPreferenceSerializer,
        responses=NotificationPreferenceSerializer,
    )
    def patch(self, request):
        serializer = NotificationPreferenceSerializer(
            self._get_object(request), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)
