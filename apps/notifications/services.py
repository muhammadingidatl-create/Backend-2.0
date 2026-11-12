"""Создание уведомлений по событиям заявок.

Вызывается из сервисов заявок. Никаких внешних каналов: пишем в БД и всё —
это делает уведомления частью той же транзакции, что и сама смена статуса,
и не даёт «отправили письмо, а статус откатился».
"""

from django.contrib.auth import get_user_model
from django.db import transaction

from apps.users.models import RoleCode

from .emails import send_batch
from .models import Notification, NotificationType

User = get_user_model()


def notify(recipients, *, type, title, body="", ticket=None, exclude=None):
    """Создаёт уведомления пачкой, пропуская автора действия и дубли."""
    seen = set()
    objects = []
    for user in recipients:
        if user is None or user.pk in seen or (exclude and user.pk == exclude.pk):
            continue
        seen.add(user.pk)
        objects.append(
            Notification(recipient=user, type=type, title=title, body=body, ticket=ticket)
        )
    if not objects:
        return objects

    created = Notification.objects.bulk_create(objects)
    # Письма отправляем только после успешного коммита: если транзакция
    # откатится, пользователь не получит письмо о том, чего не произошло.
    transaction.on_commit(lambda: send_batch(created))
    return created


def dispatchers():
    return User.objects.filter(roles__code=RoleCode.DISPATCHER, is_active=True)


def ticket_created(ticket, *, actor):
    notify(
        dispatchers(),
        type=NotificationType.TICKET_CREATED,
        title=f"Новая заявка {ticket.number}",
        body=ticket.title,
        ticket=ticket,
        exclude=actor,
    )


def ticket_assigned(ticket, *, actor):
    notify(
        [ticket.assignee],
        type=NotificationType.TICKET_ASSIGNED,
        title=f"Вам назначена заявка {ticket.number}",
        body=ticket.title,
        ticket=ticket,
        exclude=actor,
    )


def ticket_rejected(ticket, *, actor, reason):
    notify(
        list(dispatchers()),
        type=NotificationType.TICKET_REJECTED,
        title=f"Отказ по заявке {ticket.number}",
        body=reason,
        ticket=ticket,
        exclude=actor,
    )


def ticket_completed(ticket, *, actor):
    notify(
        [ticket.applicant],
        type=NotificationType.TICKET_COMPLETED,
        title=f"Заявка {ticket.number} выполнена",
        body="Подтвердите выполнение и оцените результат.",
        ticket=ticket,
        exclude=actor,
    )


def ticket_reopened(ticket, *, actor, reason):
    notify(
        [ticket.assignee, *dispatchers()],
        type=NotificationType.TICKET_REOPENED,
        title=f"Заявка {ticket.number} переоткрыта",
        body=reason,
        ticket=ticket,
        exclude=actor,
    )


def ticket_closed(ticket, *, actor):
    notify(
        [ticket.assignee],
        type=NotificationType.TICKET_CLOSED,
        title=f"Заявка {ticket.number} закрыта",
        body=f"Оценка: {ticket.rating}",
        ticket=ticket,
        exclude=actor,
    )


def ticket_cancelled(ticket, *, actor, reason=""):
    notify(
        [ticket.assignee, ticket.applicant],
        type=NotificationType.TICKET_CANCELLED,
        title=f"Заявка {ticket.number} отменена",
        body=reason,
        ticket=ticket,
        exclude=actor,
    )


def ticket_commented(ticket, *, actor, text, internal=False):
    recipients = [ticket.assignee] if internal else [ticket.applicant, ticket.assignee]
    notify(
        recipients,
        type=NotificationType.TICKET_COMMENTED,
        title=f"Комментарий к заявке {ticket.number}",
        body=text[:500],
        ticket=ticket,
        exclude=actor,
    )
