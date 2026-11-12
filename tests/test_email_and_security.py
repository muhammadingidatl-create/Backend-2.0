"""Доставка уведомлений на почту и защита загружаемых файлов."""

import io
from datetime import time
from unittest.mock import patch

import pytest
from django.core import mail

from apps.notifications.emails import is_quiet_now, send_notification_email
from apps.notifications.models import (
    Notification,
    NotificationPreference,
    NotificationType,
)

pytestmark = pytest.mark.django_db


def create_ticket(client, payload):
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data


def file_with(head, name="photo.png", content_type="image/png"):
    upload = io.BytesIO(head + b"0" * 64)
    upload.name = name
    upload.content_type = content_type
    return upload


PNG = b"\x89PNG\r\n\x1a\n"
JPEG = b"\xff\xd8\xff\xe0"
EXE = b"MZ\x90\x00"
PDF = b"%PDF-1.7"


# --- письма ---


def test_new_ticket_sends_email_to_dispatcher(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == [dispatcher.email]
    assert message.subject.startswith("[Help-desk] ")
    assert "Новая заявка" in message.subject


def test_email_contains_ticket_number_and_link(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        data = create_ticket(auth(applicant), ticket_payload)

    body = mail.outbox[0].body
    assert data["number"] in body
    assert "/api/v1/tickets/" in body


def test_assignment_emails_executor(
    auth,
    applicant,
    executor,
    dispatcher,
    ticket_payload,
    django_capture_on_commit_callbacks,
):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    mail.outbox.clear()

    with django_capture_on_commit_callbacks(execute=True):
        auth(dispatcher).post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    assert [m.to for m in mail.outbox] == [[executor.email]]


def test_email_disabled_in_preferences_is_not_sent(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    NotificationPreference.objects.update_or_create(user=dispatcher, defaults={"email": False})
    mail.outbox.clear()

    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)

    # в системе уведомление осталось, письма нет
    assert Notification.objects.filter(recipient=dispatcher).exists()
    assert mail.outbox == []


def test_globally_disabled_email(
    auth, applicant, ticket_payload, settings, django_capture_on_commit_callbacks
):
    settings.NOTIFY_EMAIL_ENABLED = False
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)
    assert mail.outbox == []


def test_smtp_failure_does_not_break_request(
    auth, applicant, ticket_payload, django_capture_on_commit_callbacks
):
    """Упавший SMTP не должен ронять создание заявки."""
    with (
        django_capture_on_commit_callbacks(execute=True),
        patch("apps.notifications.emails.send_mail", side_effect=OSError("smtp down")),
    ):
        response = auth(applicant).post("/api/v1/tickets/", ticket_payload, format="json")
    assert response.status_code == 201


def test_email_is_not_sent_before_commit(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    """Письмо уходит только после коммита — иначе можно уведомить об откате."""
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        create_ticket(auth(applicant), ticket_payload)
        assert mail.outbox == [], "письмо ушло до коммита транзакции"

    assert len(callbacks) == 1
    assert len(mail.outbox) == 1


def test_notification_without_recipient_email_is_skipped(applicant, ticket_payload):
    applicant.email = ""
    notification = Notification(
        recipient=applicant, type=NotificationType.TICKET_CREATED, title="Тест"
    )
    assert send_notification_email(notification) is False


# --- тихий режим ---


@pytest.mark.parametrize(
    "start,end,now,expected",
    [
        (time(22, 0), time(8, 0), time(23, 30), True),  # интервал через полночь
        (time(22, 0), time(8, 0), time(7, 0), True),
        (time(22, 0), time(8, 0), time(12, 0), False),
        (time(9, 0), time(18, 0), time(12, 0), True),  # обычный интервал
        (time(9, 0), time(18, 0), time(20, 0), False),
    ],
)
def test_quiet_hours_including_midnight_crossing(start, end, now, expected, applicant):
    from datetime import datetime

    from django.utils import timezone

    preference = NotificationPreference(
        user=applicant, quiet_mode=True, quiet_start=start, quiet_end=end
    )
    moment = timezone.make_aware(datetime(2026, 9, 9, now.hour, now.minute))
    assert is_quiet_now(preference, now=moment) is expected


def test_quiet_mode_suppresses_email_but_keeps_notification(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    NotificationPreference.objects.update_or_create(
        user=dispatcher,
        defaults={
            "email": True,
            "quiet_mode": True,
            "quiet_start": time(0, 0),
            "quiet_end": time(23, 59),
        },
    )
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)

    assert Notification.objects.filter(recipient=dispatcher).exists()
    assert mail.outbox == []


# --- защита загружаемых файлов ---


def test_file_type_is_checked_by_content_not_header(auth, applicant, ticket_payload):
    """Подделанный Content-Type не должен пропустить исполняемый файл."""
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]

    response = auth(applicant).post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": file_with(EXE, name="innocent.png", content_type="image/png")},
        format="multipart",
    )
    assert response.status_code == 409
    assert response.data["code"] == "ATTACHMENT_TYPE_NOT_ALLOWED"


@pytest.mark.parametrize(
    "head,expected",
    [(PNG, "image/png"), (JPEG, "image/jpeg"), (PDF, "application/pdf")],
)
def test_real_types_are_accepted_and_stored(head, expected, auth, applicant, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    response = auth(applicant).post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": file_with(head, content_type="application/octet-stream")},
        format="multipart",
    )
    assert response.status_code == 201
    # сохраняем распознанный тип, а не то, что прислал клиент
    assert response.data["content_type"] == expected


# --- прод-настройки ---


def test_production_requires_real_secret_key(monkeypatch):
    """С DEBUG=0 и дефолтным ключом приложение обязано не стартовать."""
    import importlib

    from django.core.exceptions import ImproperlyConfigured

    # Ключ задаём явно: иначе результат зависит от того, есть ли на машине .env
    monkeypatch.setenv("DJANGO_DEBUG", "0")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "dev-insecure-secret-key")
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "helpdesk.campus.ru")

    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        importlib.reload(importlib.import_module("config.settings"))


def test_production_requires_explicit_allowed_hosts(monkeypatch):
    import importlib

    from django.core.exceptions import ImproperlyConfigured

    monkeypatch.setenv("DJANGO_DEBUG", "0")
    monkeypatch.setenv("DJANGO_SECRET_KEY", "x" * 60)
    monkeypatch.setenv("DJANGO_ALLOWED_HOSTS", "*")

    with pytest.raises(ImproperlyConfigured, match="DJANGO_ALLOWED_HOSTS"):
        importlib.reload(importlib.import_module("config.settings"))
