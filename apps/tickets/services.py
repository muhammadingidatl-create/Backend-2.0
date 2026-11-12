"""Бизнес-логика заявок.

Все переходы статусов проходят только через этот модуль: вьюхи не меняют
`ticket.status` напрямую. Здесь же проверяется контекст операции (кто именно
трогает заявку), а не только роль пользователя.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.common.errors import BusinessRuleViolation, ErrorCode
from apps.notifications import services as notifications

from .models import (
    MAX_REOPEN_COUNT,
    SLA_PRIORITY_FACTOR,
    Attachment,
    StatusHistory,
    TicketLink,
    TicketStatus,
)

logger = logging.getLogger(__name__)

DEFAULT_SLA_HOURS = 24


def calculate_due_at(ticket, *, since=None):
    """Срок по SLA = часы категории × коэффициент приоритета.

    Категория задаёт базовый срок (электрика чинится быстрее мебели),
    приоритет его сжимает или растягивает.
    """
    base_hours = ticket.category.default_sla_hours if ticket.category else DEFAULT_SLA_HOURS
    factor = SLA_PRIORITY_FACTOR.get(ticket.priority, 1.0)
    return (since or timezone.now()) + timedelta(hours=base_hours * factor)


@transaction.atomic
def create_ticket(ticket, *, actor):
    """Достраивает только что созданную заявку: срок SLA, история, уведомления."""
    ticket.due_at = calculate_due_at(ticket, since=ticket.created_at)
    ticket.save(update_fields=["due_at"])
    _log(ticket, actor, "", ticket.status, "Заявка создана")
    notifications.ticket_created(ticket, actor=actor)
    return ticket


def _log(ticket, actor, from_status, to_status, comment=""):
    StatusHistory.objects.create(
        ticket=ticket,
        actor=actor,
        from_status=from_status,
        to_status=to_status,
        comment=comment,
    )


def _ensure_transition(ticket, new_status):
    if not ticket.can_transition_to(new_status):
        raise BusinessRuleViolation(
            f"Переход «{ticket.get_status_display()}» → "
            f"«{TicketStatus(new_status).label}» не разрешён."
        )


@transaction.atomic
def assign(ticket, *, actor, assignee):
    """Назначить исполнителя. Доступно диспетчеру и администратору."""
    if not (actor.is_dispatcher or actor.is_admin):
        raise PermissionDenied("Назначать исполнителя может только диспетчер.")
    if not assignee.is_executor:
        raise ValidationError(
            {"assignee": "Назначить можно только пользователя с ролью «Исполнитель»."}
        )

    _ensure_transition(ticket, TicketStatus.ASSIGNED)
    previous = ticket.status
    ticket.assignee = assignee
    ticket.status = TicketStatus.ASSIGNED
    ticket.assigned_at = timezone.now()
    ticket.save(update_fields=["assignee", "status", "assigned_at", "updated_at"])
    _log(ticket, actor, previous, ticket.status, f"Назначен исполнитель: {assignee}")
    notifications.ticket_assigned(ticket, actor=actor)
    return ticket


@transaction.atomic
def start_work(ticket, *, actor):
    """Исполнитель берёт назначенную ему заявку в работу."""
    if ticket.assignee_id != actor.id and not actor.is_admin:
        raise PermissionDenied("Работать можно только со своими заявками.")

    _ensure_transition(ticket, TicketStatus.IN_PROGRESS)
    previous = ticket.status
    ticket.status = TicketStatus.IN_PROGRESS
    ticket.save(update_fields=["status", "updated_at"])
    _log(ticket, actor, previous, ticket.status)
    return ticket


@transaction.atomic
def reject(ticket, *, actor, reason):
    """Отказ исполнителя от заявки. Причина обязательна, заявка уходит в пул."""
    if ticket.assignee_id != actor.id and not actor.is_admin:
        raise PermissionDenied("Отказаться можно только от своей заявки.")
    if not reason or not reason.strip():
        raise ValidationError({"reason": "Причина отказа обязательна."})

    _ensure_transition(ticket, TicketStatus.NEW)
    previous = ticket.status
    ticket.assignee = None
    ticket.assigned_at = None
    ticket.status = TicketStatus.NEW
    ticket.save(update_fields=["assignee", "assigned_at", "status", "updated_at"])
    _log(ticket, actor, previous, ticket.status, f"Отказ исполнителя: {reason}")
    notifications.ticket_rejected(ticket, actor=actor, reason=reason)
    return ticket


@transaction.atomic
def complete(ticket, *, actor, resolution):
    """Исполнитель завершает работу. Комментарий о результате обязателен."""
    if ticket.assignee_id != actor.id and not actor.is_admin:
        raise PermissionDenied("Завершить можно только назначенную вам заявку.")
    if not resolution or not resolution.strip():
        raise ValidationError({"resolution": "Опишите, что было сделано."})

    _ensure_transition(ticket, TicketStatus.DONE)
    if (
        settings.REQUIRE_AFTER_PHOTO
        and not ticket.attachments.filter(kind=Attachment.Kind.AFTER).exists()
    ):
        raise BusinessRuleViolation(
            "Перед завершением приложите фото результата (kind=after).",
            business_code=ErrorCode.PHOTO_AFTER_REQUIRED,
        )
    previous = ticket.status
    ticket.status = TicketStatus.DONE
    ticket.resolution = resolution
    ticket.completed_at = timezone.now()
    ticket.save(update_fields=["status", "resolution", "completed_at", "updated_at"])
    _log(ticket, actor, previous, ticket.status, resolution)
    notifications.ticket_completed(ticket, actor=actor)
    return ticket


@transaction.atomic
def confirm(ticket, *, actor, rating, comment=""):
    """Заявитель подтверждает выполнение и ставит оценку. Заявка закрывается."""
    if ticket.applicant_id != actor.id and not actor.is_admin:
        raise PermissionDenied("Подтвердить выполнение может только заявитель.")
    if rating is None:
        raise ValidationError({"rating": "Оценка обязательна при закрытии заявки."})

    _ensure_transition(ticket, TicketStatus.CLOSED)
    previous = ticket.status
    ticket.status = TicketStatus.CLOSED
    ticket.rating = rating
    ticket.closed_at = timezone.now()
    ticket.save(update_fields=["status", "rating", "closed_at", "updated_at"])
    _log(ticket, actor, previous, ticket.status, comment)
    notifications.ticket_closed(ticket, actor=actor)
    return ticket


@transaction.atomic
def reopen(ticket, *, actor, reason):
    """Переоткрытие заявителем. Разрешено один раз и только из статуса «Выполнена»."""
    if ticket.applicant_id != actor.id and not actor.is_admin:
        raise PermissionDenied("Переоткрыть заявку может только её автор.")
    if ticket.reopen_count >= MAX_REOPEN_COUNT:
        raise BusinessRuleViolation(
            "Заявку можно переоткрыть только один раз.",
            business_code=ErrorCode.TASK_REOPEN_LIMIT_REACHED,
        )
    if not reason or not reason.strip():
        raise ValidationError({"reason": "Укажите, что именно не устроило."})

    _ensure_transition(ticket, TicketStatus.REOPENED)
    previous = ticket.status
    ticket.status = TicketStatus.REOPENED
    ticket.reopen_count += 1
    ticket.completed_at = None
    # Переоткрытие — это новый цикл работ, значит и срок считается заново.
    ticket.due_at = calculate_due_at(ticket)
    ticket.save(update_fields=["status", "reopen_count", "completed_at", "due_at", "updated_at"])
    _log(ticket, actor, previous, ticket.status, reason)
    notifications.ticket_reopened(ticket, actor=actor, reason=reason)
    return ticket


@transaction.atomic
def cancel(ticket, *, actor, reason=""):
    """Отмена заявки автором (пока не закрыта), диспетчером или админом."""
    is_owner = ticket.applicant_id == actor.id
    if not (is_owner or actor.is_dispatcher or actor.is_admin):
        raise PermissionDenied("Отменить заявку может автор, диспетчер или админ.")

    _ensure_transition(ticket, TicketStatus.CANCELLED)
    previous = ticket.status
    ticket.status = TicketStatus.CANCELLED
    ticket.cancel_reason = reason
    ticket.save(update_fields=["status", "cancel_reason", "updated_at"])
    _log(ticket, actor, previous, ticket.status, reason)
    notifications.ticket_cancelled(ticket, actor=actor, reason=reason)
    return ticket


#: Статусы, которые нельзя выставить напрямую: у них есть свои команды
#: с обязательными полями (результат работ, оценка, причина).
GUARDED_STATUSES = {TicketStatus.DONE, TicketStatus.CLOSED, TicketStatus.REOPENED}


@transaction.atomic
def change_status(ticket, *, actor, new_status, comment=""):
    """Смена статуса диспетчером в рамках его полномочий.

    Завершение, закрытие и переоткрытие сюда не входят: иначе через этот метод
    можно было бы закрыть заявку без оценки заявителя и без описания работ.
    """
    if not (actor.is_dispatcher or actor.is_admin):
        raise PermissionDenied("Менять статус напрямую может только диспетчер.")
    if new_status in GUARDED_STATUSES:
        raise BusinessRuleViolation(
            f"Статус «{TicketStatus(new_status).label}» выставляется только "
            f"через соответствующее действие: там есть обязательные поля."
        )

    _ensure_transition(ticket, new_status)
    if new_status == TicketStatus.ASSIGNED and ticket.assignee_id is None:
        raise BusinessRuleViolation("Нельзя перевести в «Назначена» заявку без исполнителя.")

    previous = ticket.status
    ticket.status = new_status
    ticket.save(update_fields=["status", "updated_at"])
    _log(ticket, actor, previous, new_status, comment)
    return ticket


# --- вложения ---

#: Сигнатуры файлов (magic bytes). Заголовку Content-Type от клиента верить
#: нельзя: он подделывается тривиально, а мы храним и отдаём эти файлы обратно.
FILE_SIGNATURES = (
    ("image/jpeg", lambda head: head.startswith(b"\xff\xd8\xff")),
    ("image/png", lambda head: head.startswith(b"\x89PNG\r\n\x1a\n")),
    ("image/webp", lambda head: head[:4] == b"RIFF" and head[8:12] == b"WEBP"),
    (
        "image/heic",
        lambda head: head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"mif1"),
    ),
    ("application/pdf", lambda head: head.startswith(b"%PDF-")),
)


def sniff_content_type(file):
    """Определяет тип по содержимому файла, а не по словам клиента."""
    position = file.tell()
    file.seek(0)
    head = file.read(16)
    file.seek(position)
    for content_type, matches in FILE_SIGNATURES:
        if matches(head):
            return content_type
    return None


@transaction.atomic
def add_attachment(ticket, *, actor, file, kind):
    """Прикрепить файл к заявке с проверкой типа, размера и количества.

    Валидация именно здесь, а не на клиенте: клиент может быть любой,
    а правило одно.
    """
    is_participant = actor.id in {ticket.applicant_id, ticket.assignee_id}
    if not (is_participant or actor.is_dispatcher or actor.is_admin):
        raise PermissionDenied("Прикреплять файлы могут участники заявки.")
    if ticket.is_terminal:
        raise BusinessRuleViolation("Заявка закрыта, файлы больше не принимаются.")

    if file.size > settings.MAX_ATTACHMENT_SIZE:
        limit_mb = settings.MAX_ATTACHMENT_SIZE // (1024 * 1024)
        raise BusinessRuleViolation(
            f"Файл больше допустимых {limit_mb} МБ.",
            business_code=ErrorCode.ATTACHMENT_TOO_LARGE,
        )

    declared_type = getattr(file, "content_type", "") or ""
    actual_type = sniff_content_type(file)
    if actual_type is None or actual_type not in settings.ALLOWED_ATTACHMENT_TYPES:
        raise BusinessRuleViolation(
            f"Тип файла {declared_type or 'неизвестен'} не поддерживается. "
            f"Разрешены изображения и PDF.",
            business_code=ErrorCode.ATTACHMENT_TYPE_NOT_ALLOWED,
        )
    if declared_type and declared_type != actual_type:
        logger.warning(
            "Вложение к заявке %s: заявленный тип %s не совпал с фактическим %s",
            ticket.pk,
            declared_type,
            actual_type,
        )

    if ticket.attachments.filter(kind=kind).count() >= settings.MAX_ATTACHMENTS_PER_KIND:
        raise BusinessRuleViolation(
            f"На этап можно приложить не больше {settings.MAX_ATTACHMENTS_PER_KIND} файлов.",
            business_code=ErrorCode.ATTACHMENT_LIMIT_REACHED,
        )

    return Attachment.objects.create(
        ticket=ticket,
        file=file,
        kind=kind,
        uploaded_by=actor,
        original_name=getattr(file, "name", "")[:255],
        size=file.size,
        content_type=actual_type,
    )


# --- связи заявок ---


@transaction.atomic
def link_tickets(source, *, actor, target, kind):
    """Связать две заявки. Доступно службе: заявитель чужих заявок не видит."""
    if not (actor.is_dispatcher or actor.is_manager or actor.is_admin):
        raise PermissionDenied("Связывать заявки может диспетчер или руководитель.")
    if source.pk == target.pk:
        raise BusinessRuleViolation(
            "Нельзя связать заявку саму с собой.",
            business_code=ErrorCode.TICKET_LINK_INVALID,
        )

    link, created = TicketLink.objects.get_or_create(
        source=source, target=target, kind=kind, defaults={"created_by": actor}
    )
    if not created:
        raise BusinessRuleViolation(
            "Такая связь уже есть.", business_code=ErrorCode.TICKET_LINK_INVALID
        )
    return link
