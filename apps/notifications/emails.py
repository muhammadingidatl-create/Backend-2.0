"""Доставка уведомлений на почту.

Письмо — это побочный эффект: оно не должно ломать основную операцию.
Поэтому отправка идёт после успешного коммита транзакции
(`transaction.on_commit`), а любая ошибка SMTP только логируется.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone

from .models import NotificationPreference

logger = logging.getLogger(__name__)


def is_quiet_now(preference, now=None):
    """Тихий режим: интервал может пересекать полночь (например, 22:00–08:00)."""
    if not (preference.quiet_mode and preference.quiet_start and preference.quiet_end):
        return False
    now = (now or timezone.localtime()).time()
    start, end = preference.quiet_start, preference.quiet_end
    if start <= end:
        return start <= now <= end
    return now >= start or now <= end


def should_send_email(notification):
    recipient = notification.recipient
    if not settings.NOTIFY_EMAIL_ENABLED or not recipient.email:
        return False
    # Заблокированным и ещё не подтверждённым письма не отправляем:
    # доступа к системе у них нет, а адрес может быть чужим.
    if not recipient.is_approved:
        return False
    preference, _ = NotificationPreference.objects.get_or_create(user=recipient)
    if not preference.email:
        return False
    return not is_quiet_now(preference)


def build_message(notification):
    # Ссылка на ресурс API: адрес веб-интерфейса задаётся отдельно,
    # когда он появится, — здесь достаточно однозначного указателя на заявку.
    ticket_url = (
        f"{settings.SITE_URL}/api/v1/tickets/{notification.ticket_id}/"
        if notification.ticket_id
        else ""
    )
    body = render_to_string(
        "emails/notification.txt",
        {"notification": notification, "ticket_url": ticket_url},
    )
    return f"{settings.EMAIL_SUBJECT_PREFIX}{notification.title}", body


def send_notification_email(notification):
    """Отправляет одно письмо. Никогда не поднимает исключение наверх."""
    if not should_send_email(notification):
        return False

    subject, body = build_message(notification)
    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[notification.recipient.email],
            fail_silently=False,
        )
        return True
    except Exception:
        # Заявка уже создана и статус уже изменён — падать из-за письма нельзя.
        logger.exception(
            "Не удалось отправить письмо уведомления %s пользователю %s",
            notification.pk,
            notification.recipient_id,
        )
        return False


def send_batch(notifications):
    return sum(send_notification_email(n) for n in notifications)
