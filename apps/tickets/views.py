from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status as http_status
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import BusinessRuleViolation
from apps.notifications import services as notifications
from apps.users.models import User
from apps.users.permissions import IsApprovedUser, IsDispatcherOrAdmin

from . import services
from .filters import TicketFilter
from .models import (
    Attachment,
    Category,
    Comment,
    Location,
    Ticket,
    TicketStatus,
)
from .permissions import TicketObjectPermission
from .serializers import (
    AssignSerializer,
    AttachmentSerializer,
    AttachmentUploadSerializer,
    CancelSerializer,
    CategorySerializer,
    CommentSerializer,
    CompleteSerializer,
    ConfirmSerializer,
    LocationSerializer,
    ReasonSerializer,
    StatusChangeSerializer,
    TicketCreateSerializer,
    TicketDetailSerializer,
    TicketLinkCreateSerializer,
    TicketLinkSerializer,
    TicketListSerializer,
    TicketUpdateSerializer,
)

EDITABLE_STATUSES = {TicketStatus.NEW, TicketStatus.ASSIGNED}


@extend_schema(tags=["tickets"], responses={(200, "application/octet-stream"): None})
class AttachmentDownloadView(APIView):
    """Отдача вложения с проверкой прав на заявку.

    Файлы не лежат в публичной раздаче: фотографии помещений и документы
    доступны только участникам заявки и сотрудникам службы.
    """

    permission_classes = (IsApprovedUser,)

    def get(self, request, pk):
        # Ищем среди вложений видимых заявок: на чужой файл ответ 404, а не 403 —
        # существование чужой заявки не раскрываем.
        attachment = get_object_or_404(
            Attachment.objects.filter(
                ticket__in=Ticket.objects.visible_to(request.user)
            ).select_related("ticket"),
            pk=pk,
        )
        return FileResponse(
            attachment.file.open("rb"),
            as_attachment=True,
            filename=attachment.original_name or attachment.file.name,
            content_type=attachment.content_type or "application/octet-stream",
        )


class CategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Category.objects.filter(is_active=True)
    serializer_class = CategorySerializer


class LocationViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Location.objects.all()
    serializer_class = LocationSerializer
    filterset_fields = ("building", "floor", "zone")


class TicketViewSet(viewsets.ModelViewSet):
    """CRUD и действия над заявками."""

    permission_classes = (TicketObjectPermission,)
    filterset_class = TicketFilter
    search_fields = ("title", "description", "number")
    ordering_fields = ("created_at", "priority", "status", "due_at")

    def get_queryset(self):
        """Видимость данных — первый слой RBAC (контекст, а не только роль)."""
        if getattr(self, "swagger_fake_view", False):
            # генератор OpenAPI-схемы дёргает queryset без пользователя
            return Ticket.objects.none()
        return (
            Ticket.objects.visible_to(self.request.user)
            .select_related("applicant", "assignee", "category", "location")
            .prefetch_related("comments__author", "history__actor", "attachments")
        )

    def get_serializer_class(self):
        if self.action == "create":
            return TicketCreateSerializer
        if self.action in {"update", "partial_update"}:
            return TicketUpdateSerializer
        if self.action == "list":
            return TicketListSerializer
        return TicketDetailSerializer

    def perform_create(self, serializer):
        serializer.save(applicant=self.request.user, status=TicketStatus.NEW)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        ticket = services.create_ticket(serializer.instance, actor=request.user)
        return Response(
            TicketDetailSerializer(ticket, context={"request": request}).data,
            status=http_status.HTTP_201_CREATED,
        )

    def perform_update(self, serializer):
        if serializer.instance.status not in EDITABLE_STATUSES:
            raise BusinessRuleViolation("Редактировать можно только новую или назначенную заявку.")
        serializer.save()

    def perform_destroy(self, instance):
        """Удаления как такового нет: заявка отменяется (аудит важнее)."""
        services.cancel(instance, actor=self.request.user, reason="Удалена автором")

    def _respond(self, ticket):
        # Перечитываем заявку: после смены статуса prefetch-кэш истории устарел.
        # Берём базовый queryset, а не get_queryset(): после отказа исполнителя
        # заявка уже вне его видимости, но ответ на его же действие вернуть надо.
        fresh = (
            Ticket.objects.select_related("applicant", "assignee", "category", "location")
            .prefetch_related("comments__author", "history__actor")
            .get(pk=ticket.pk)
        )
        return Response(TicketDetailSerializer(fresh, context={"request": self.request}).data)

    @extend_schema(request=AssignSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsDispatcherOrAdmin])
    def assign(self, request, pk=None):
        """Назначить исполнителя (диспетчер / администратор)."""
        ticket = self.get_object()
        payload = AssignSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        assignee = get_object_or_404(User, pk=payload.validated_data["assignee_id"])
        return self._respond(services.assign(ticket, actor=request.user, assignee=assignee))

    @extend_schema(request=None, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"], url_path="start")
    def start(self, request, pk=None):
        """Взять заявку в работу (исполнитель)."""
        return self._respond(services.start_work(self.get_object(), actor=request.user))

    @extend_schema(request=ReasonSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """Отказаться от заявки с указанием причины (исполнитель)."""
        payload = ReasonSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.reject(
                self.get_object(),
                actor=request.user,
                reason=payload.validated_data["reason"],
            )
        )

    @extend_schema(request=CompleteSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        """Завершить работы (исполнитель). Описание результата обязательно."""
        payload = CompleteSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.complete(
                self.get_object(),
                actor=request.user,
                resolution=payload.validated_data["resolution"],
            )
        )

    @extend_schema(request=ConfirmSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        """Подтвердить выполнение и оценить результат (заявитель)."""
        payload = ConfirmSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.confirm(
                self.get_object(),
                actor=request.user,
                rating=payload.validated_data["rating"],
                comment=payload.validated_data.get("comment", ""),
            )
        )

    @extend_schema(request=ReasonSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        """Переоткрыть заявку (заявитель, один раз)."""
        payload = ReasonSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.reopen(
                self.get_object(),
                actor=request.user,
                reason=payload.validated_data["reason"],
            )
        )

    @extend_schema(request=CancelSerializer, responses=TicketDetailSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Отменить заявку (автор, диспетчер, администратор)."""
        payload = CancelSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.cancel(
                self.get_object(),
                actor=request.user,
                reason=payload.validated_data.get("reason", ""),
            )
        )

    @extend_schema(request=StatusChangeSerializer, responses=TicketDetailSerializer)
    @action(
        detail=True, methods=["post"], url_path="status", permission_classes=[IsDispatcherOrAdmin]
    )
    def change_status(self, request, pk=None):
        """Прямая смена статуса (диспетчер / администратор)."""
        payload = StatusChangeSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        return self._respond(
            services.change_status(
                self.get_object(),
                actor=request.user,
                new_status=payload.validated_data["status"],
                comment=payload.validated_data.get("comment", ""),
            )
        )

    @extend_schema(
        responses=TicketDetailSerializer,
        description="Поиск заявки по человекочитаемому номеру вида 2026-00001.",
    )
    @action(detail=False, methods=["get"], url_path=r"by-number/(?P<number>[\w-]+)")
    def by_number(self, request, number=None):
        """Заявка по бизнес-номеру — с той же проверкой видимости, что и по id."""
        ticket = get_object_or_404(self.get_queryset(), number=number)
        self.check_object_permissions(request, ticket)
        return Response(TicketDetailSerializer(ticket, context={"request": request}).data)

    @extend_schema(
        request=AttachmentUploadSerializer,
        responses={200: AttachmentSerializer(many=True), 201: AttachmentSerializer},
    )
    @action(
        detail=True,
        methods=["get", "post"],
        parser_classes=[MultiPartParser, FormParser],
    )
    def attachments(self, request, pk=None):
        """Файлы заявки: фото «до», «после» и прочие вложения."""
        ticket = self.get_object()
        if request.method == "GET":
            return Response(
                AttachmentSerializer(
                    ticket.attachments.select_related("uploaded_by"), many=True
                ).data
            )

        payload = AttachmentUploadSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        attachment = services.add_attachment(
            ticket,
            actor=request.user,
            file=payload.validated_data["file"],
            kind=payload.validated_data["kind"],
        )
        return Response(AttachmentSerializer(attachment).data, status=http_status.HTTP_201_CREATED)

    @extend_schema(
        request=TicketLinkCreateSerializer,
        responses={200: TicketLinkSerializer(many=True), 201: TicketLinkSerializer},
    )
    @action(detail=True, methods=["get", "post"])
    def links(self, request, pk=None):
        """Связи заявки: дубликаты, связанные, блокирующие."""
        ticket = self.get_object()
        if request.method == "GET":
            return Response(
                TicketLinkSerializer(
                    ticket.links_from.select_related("target"),
                    many=True,
                    context={"request": request},
                ).data
            )

        payload = TicketLinkCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        target = get_object_or_404(Ticket, pk=payload.validated_data["target_id"])
        link = services.link_tickets(
            ticket,
            actor=request.user,
            target=target,
            kind=payload.validated_data["kind"],
        )
        return Response(TicketLinkSerializer(link).data, status=http_status.HTTP_201_CREATED)

    @extend_schema(
        request=CommentSerializer,
        responses={200: CommentSerializer(many=True), 201: CommentSerializer},
    )
    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        """Список комментариев и добавление нового."""
        ticket = self.get_object()
        if request.method == "GET":
            qs = ticket.comments.select_related("author").all()
            if not request.user.has_role("executor", "dispatcher", "manager", "admin"):
                qs = qs.filter(is_internal=False)
            return Response(CommentSerializer(qs, many=True).data)

        payload = CommentSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        if payload.validated_data.get("is_internal") and not request.user.has_role(
            "executor", "dispatcher", "manager", "admin"
        ):
            payload.validated_data["is_internal"] = False
        comment = Comment.objects.create(
            ticket=ticket, author=request.user, **payload.validated_data
        )
        notifications.ticket_commented(
            ticket,
            actor=request.user,
            text=comment.text,
            internal=comment.is_internal,
        )
        return Response(CommentSerializer(comment).data, status=http_status.HTTP_201_CREATED)
