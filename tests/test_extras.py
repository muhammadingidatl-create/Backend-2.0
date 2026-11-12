"""Дополнительная функциональность: SLA, номера, вложения, связи, уведомления, отчёты."""

import io

import pytest
from django.utils import timezone

from apps.notifications.models import Notification, NotificationType
from apps.tickets.models import Ticket, TicketLink
from apps.tickets.services import calculate_due_at

pytestmark = pytest.mark.django_db


def create_ticket(client, payload):
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data


def png_file(name="photo.png", size=64, content_type="image/png"):
    upload = io.BytesIO(b"\x89PNG\r\n\x1a\n" + b"0" * size)
    upload.name = name
    upload.content_type = content_type
    return upload


# --- номера заявок ---


def test_ticket_gets_human_readable_number(auth, applicant, ticket_payload):
    data = create_ticket(auth(applicant), ticket_payload)
    year = timezone.now().year
    assert data["number"] == f"{year}-00001"


def test_numbers_are_sequential(auth, applicant, ticket_payload):
    client = auth(applicant)
    first = create_ticket(client, ticket_payload)["number"]
    second = create_ticket(client, ticket_payload)["number"]
    assert int(second.split("-")[1]) == int(first.split("-")[1]) + 1


def test_search_by_number(auth, applicant, ticket_payload):
    client = auth(applicant)
    number = create_ticket(client, ticket_payload)["number"]

    response = client.get(f"/api/v1/tickets/by-number/{number}/")
    assert response.status_code == 200
    assert response.data["number"] == number


def test_search_by_number_respects_visibility(auth, applicant, other_applicant, ticket_payload):
    number = create_ticket(auth(applicant), ticket_payload)["number"]
    response = auth(other_applicant).get(f"/api/v1/tickets/by-number/{number}/")
    assert response.status_code == 404


# --- SLA ---


def test_due_date_is_calculated_from_category_and_priority(auth, applicant, ticket_payload):
    data = create_ticket(auth(applicant), ticket_payload)
    assert data["due_at"] is not None
    assert data["is_overdue"] is False


def test_high_priority_gets_tighter_deadline(applicant, category, location):
    normal = Ticket(category=category, priority="normal", applicant=applicant)
    high = Ticket(category=category, priority="high", applicant=applicant)
    now = timezone.now()
    assert calculate_due_at(high, since=now) < calculate_due_at(normal, since=now)


def test_overdue_filter_finds_expired_tickets(auth, applicant, ticket_payload):
    client = auth(applicant)
    data = create_ticket(client, ticket_payload)
    Ticket.objects.filter(id=data["id"]).update(
        due_at=timezone.now() - timezone.timedelta(hours=1)
    )

    assert client.get("/api/v1/tickets/?overdue=true").data["count"] == 1
    assert client.get("/api/v1/tickets/?overdue=false").data["count"] == 0
    assert client.get(f"/api/v1/tickets/{data['id']}/").data["is_overdue"] is True


def test_reopen_recalculates_deadline(auth, applicant, executor, dispatcher, ticket_payload):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)["id"]
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "готово"})

    Ticket.objects.filter(id=ticket_id).update(due_at=timezone.now() - timezone.timedelta(days=1))
    response = app_client.post(f"/api/v1/tickets/{ticket_id}/reopen/", {"reason": "не помогло"})
    assert response.status_code == 200
    assert response.data["is_overdue"] is False


# --- вложения ---


def test_upload_photo_to_ticket(auth, applicant, ticket_payload):
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_file(), "kind": "before"},
        format="multipart",
    )
    assert response.status_code == 201, response.data
    assert response.data["kind"] == "before"
    assert response.data["content_type"] == "image/png"


def test_reject_oversized_file(auth, applicant, ticket_payload, settings):
    settings.MAX_ATTACHMENT_SIZE = 100
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_file(size=500), "kind": "extra"},
        format="multipart",
    )
    assert response.status_code == 409
    assert response.data["code"] == "ATTACHMENT_TOO_LARGE"


def test_reject_disallowed_file_type(auth, applicant, ticket_payload):
    """Тип определяется по содержимому: исполняемый файл не пройдёт."""
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]

    executable = io.BytesIO(b"MZ\x90\x00" + b"0" * 64)
    executable.name = "photo.png"  # маскировка под картинку не помогает
    executable.content_type = "image/png"

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": executable},
        format="multipart",
    )
    assert response.status_code == 409
    assert response.data["code"] == "ATTACHMENT_TYPE_NOT_ALLOWED"


def test_attachment_count_is_limited(auth, applicant, ticket_payload, settings):
    settings.MAX_ATTACHMENTS_PER_KIND = 2
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]

    for _ in range(2):
        assert (
            client.post(
                f"/api/v1/tickets/{ticket_id}/attachments/",
                {"file": png_file(), "kind": "before"},
                format="multipart",
            ).status_code
            == 201
        )

    response = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_file(), "kind": "before"},
        format="multipart",
    )
    assert response.status_code == 409
    assert response.data["code"] == "ATTACHMENT_LIMIT_REACHED"


def test_stranger_cannot_attach_file(auth, applicant, other_applicant, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    response = auth(other_applicant).post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_file()},
        format="multipart",
    )
    assert response.status_code == 404


def test_completion_requires_after_photo_when_enabled(
    auth, applicant, executor, dispatcher, ticket_payload, settings
):
    settings.REQUIRE_AFTER_PHOTO = True
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)["id"]
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")

    response = exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "сделал"})
    assert response.status_code == 409
    assert response.data["code"] == "PHOTO_AFTER_REQUIRED"

    exec_client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_file(), "kind": "after"},
        format="multipart",
    )
    assert (
        exec_client.post(
            f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "сделал"}
        ).status_code
        == 200
    )


# --- связи заявок ---


def test_dispatcher_links_duplicate_tickets(auth, applicant, dispatcher, ticket_payload):
    app_client, disp_client = auth(applicant), auth(dispatcher)
    first = create_ticket(app_client, ticket_payload)["id"]
    second = create_ticket(app_client, ticket_payload)["id"]

    response = disp_client.post(
        f"/api/v1/tickets/{second}/links/", {"target_id": first, "kind": "duplicate"}
    )
    assert response.status_code == 201
    assert response.data["kind"] == "duplicate"
    assert TicketLink.objects.count() == 1


def test_applicant_cannot_link_tickets(auth, applicant, ticket_payload):
    client = auth(applicant)
    first = create_ticket(client, ticket_payload)["id"]
    second = create_ticket(client, ticket_payload)["id"]

    response = client.post(
        f"/api/v1/tickets/{second}/links/", {"target_id": first, "kind": "related"}
    )
    assert response.status_code == 403


def test_ticket_cannot_be_linked_to_itself(auth, applicant, dispatcher, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    response = auth(dispatcher).post(
        f"/api/v1/tickets/{ticket_id}/links/",
        {"target_id": ticket_id, "kind": "related"},
    )
    assert response.status_code == 409
    assert response.data["code"] == "TICKET_LINK_INVALID"


# --- уведомления ---


def test_dispatcher_is_notified_about_new_ticket(auth, applicant, dispatcher, ticket_payload):
    create_ticket(auth(applicant), ticket_payload)

    notification = Notification.objects.get(recipient=dispatcher)
    assert notification.type == NotificationType.TICKET_CREATED
    assert notification.is_read is False


def test_executor_is_notified_about_assignment(
    auth, applicant, executor, dispatcher, ticket_payload
):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    auth(dispatcher).post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    assert Notification.objects.filter(
        recipient=executor, type=NotificationType.TICKET_ASSIGNED
    ).exists()


def test_applicant_is_notified_about_completion(
    auth, applicant, executor, dispatcher, ticket_payload
):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)["id"]
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "готово"})

    assert Notification.objects.filter(
        recipient=applicant, type=NotificationType.TICKET_COMPLETED
    ).exists()


def test_actor_does_not_notify_himself(auth, applicant, dispatcher, ticket_payload):
    """Диспетчер, создавший заявку сам, не должен получить о ней уведомление."""
    create_ticket(auth(dispatcher), ticket_payload)
    assert not Notification.objects.filter(recipient=dispatcher).exists()


def test_notification_list_shows_only_own(auth, applicant, dispatcher, ticket_payload):
    create_ticket(auth(applicant), ticket_payload)

    assert auth(dispatcher).get("/api/v1/notifications/").data["count"] == 1
    assert auth(applicant).get("/api/v1/notifications/").data["count"] == 0


def test_mark_notification_read(auth, applicant, dispatcher, ticket_payload):
    create_ticket(auth(applicant), ticket_payload)
    client = auth(dispatcher)

    assert client.get("/api/v1/notifications/unread-count/").data["unread"] == 1
    notification_id = client.get("/api/v1/notifications/").data["results"][0]["id"]

    assert client.post(f"/api/v1/notifications/{notification_id}/read/").data["is_read"]
    assert client.get("/api/v1/notifications/unread-count/").data["unread"] == 0


def test_mark_all_notifications_read(auth, applicant, dispatcher, ticket_payload):
    client = auth(applicant)
    create_ticket(client, ticket_payload)
    create_ticket(client, ticket_payload)

    disp = auth(dispatcher)
    assert disp.post("/api/v1/notifications/read-all/").data["marked_read"] == 2
    assert disp.get("/api/v1/notifications/unread-count/").data["unread"] == 0


def test_notification_preferences_roundtrip(auth, applicant):
    client = auth(applicant)
    assert client.get("/api/v1/notifications/preferences/").data["email"] is True

    response = client.patch("/api/v1/notifications/preferences/", {"email": False})
    assert response.status_code == 200
    assert response.data["email"] is False


def test_quiet_mode_requires_interval(auth, applicant):
    response = auth(applicant).patch("/api/v1/notifications/preferences/", {"quiet_mode": True})
    assert response.status_code == 400


# --- отчёты ---


def test_summary_report_for_manager(auth, applicant, manager, ticket_payload):
    create_ticket(auth(applicant), ticket_payload)

    response = auth(manager).get("/api/v1/reports/summary/")
    assert response.status_code == 200
    assert response.data["total"] == 1
    assert response.data["by_status"]["new"] == 1
    assert response.data["open"] == 1


def test_summary_counts_overdue(auth, applicant, manager, ticket_payload):
    data = create_ticket(auth(applicant), ticket_payload)
    Ticket.objects.filter(id=data["id"]).update(
        due_at=timezone.now() - timezone.timedelta(hours=2)
    )
    assert auth(manager).get("/api/v1/reports/summary/").data["overdue"] == 1


def test_executor_report(auth, applicant, executor, dispatcher, manager, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    auth(dispatcher).post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    rows = auth(manager).get("/api/v1/reports/executors/").data
    row = next(r for r in rows if r["email"] == executor.email)
    assert row["assigned"] == 1


def test_applicant_cannot_read_reports(auth, applicant):
    assert auth(applicant).get("/api/v1/reports/summary/").status_code == 403


def test_csv_export(auth, applicant, manager, ticket_payload):
    create_ticket(auth(applicant), ticket_payload)

    response = auth(manager).get("/api/v1/reports/export/")
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/csv")
    body = (
        b"".join(response.streaming_content).decode()
        if response.streaming
        else response.content.decode()
    )
    assert "Номер" in body
    assert ticket_payload["title"] in body


def test_users_can_be_filtered_by_role(auth, dispatcher, executor):
    """Диспетчеру нужен список исполнителей для назначения."""
    response = auth(dispatcher).get("/api/v1/users/?roles__code=executor")
    assert response.status_code == 200
    assert [u["email"] for u in response.data["results"]] == [executor.email]
