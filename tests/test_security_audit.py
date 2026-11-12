"""Проверки по итогам аудита безопасности.

Каждый тест закрывает конкретную дыру, найденную при разборе кода перед сдачей.
"""

import io

import pytest

from apps.tickets.models import Attachment, TicketStatus

pytestmark = pytest.mark.django_db

PNG = b"\x89PNG\r\n\x1a\n"


def create_ticket(client, payload):
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data


def png_upload(name="photo.png"):
    upload = io.BytesIO(PNG + b"0" * 64)
    upload.name = name
    upload.content_type = "image/png"
    return upload


# --- 1. Подмена собственного email (захват чужой учётки через Keycloak) ---


def test_user_cannot_change_own_email(auth, applicant):
    """Email — ключ связи с Keycloak: сменив его, можно занять чужой аккаунт."""
    original = applicant.email
    response = auth(applicant).patch("/api/v1/auth/me/", {"email": "victim@campus.ru"})

    assert response.status_code == 200
    applicant.refresh_from_db()
    assert applicant.email == original


def test_user_cannot_change_own_username_or_telegram(auth, applicant):
    auth(applicant).patch("/api/v1/auth/me/", {"username": "root", "telegram_chat_id": 999})
    applicant.refresh_from_db()
    assert applicant.username != "root"
    assert applicant.telegram_chat_id is None


def test_user_can_still_edit_own_name_and_phone(auth, applicant):
    response = auth(applicant).patch(
        "/api/v1/auth/me/", {"full_name": "Новое Имя", "phone": "+79990000000"}
    )
    assert response.status_code == 200
    applicant.refresh_from_db()
    assert applicant.full_name == "Новое Имя"


def test_registration_cannot_bind_foreign_telegram(api, consent):
    from apps.users.models import User

    response = api.post(
        "/api/v1/auth/register/",
        {
            "email": "newbie@campus.ru",
            "full_name": "Новичок",
            "password": "VeryStrongPass2026!",
            "consent_accepted": True,
            "telegram_chat_id": 123456,
        },
        format="json",
    )
    assert response.status_code == 201
    assert User.objects.get(email="newbie@campus.ru").telegram_chat_id is None


# --- 2. Вложения доступны только участникам заявки ---


def test_attachment_download_requires_access(auth, applicant, other_applicant, ticket_payload):
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]
    client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_upload(), "kind": "before"},
        format="multipart",
    )
    attachment = Attachment.objects.get()
    url = f"/api/v1/attachments/{attachment.id}/download/"

    assert client.get(url).status_code == 200
    assert auth(other_applicant).get(url).status_code == 404


def test_attachment_download_requires_authentication(api, auth, applicant, ticket_payload):
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]
    client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_upload()},
        format="multipart",
    )
    attachment = Attachment.objects.get()

    assert api.get(f"/api/v1/attachments/{attachment.id}/download/").status_code == 401


def test_attachment_response_has_no_public_file_path(auth, applicant, ticket_payload):
    """В ответе не должно быть прямой ссылки на файл в хранилище."""
    client = auth(applicant)
    ticket_id = create_ticket(client, ticket_payload)["id"]
    response = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments/",
        {"file": png_upload()},
        format="multipart",
    )
    assert "file" not in response.data
    assert response.data["download_url"].endswith("/download/")


# --- 3. Прямая смена статуса не обходит обязательные поля ---


def test_dispatcher_cannot_close_ticket_bypassing_rating(
    auth, applicant, executor, dispatcher, ticket_payload
):
    app_client, disp_client, exec_client = (
        auth(applicant),
        auth(dispatcher),
        auth(executor),
    )
    ticket_id = create_ticket(app_client, ticket_payload)["id"]
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")

    # завершение без описания работ — только через /complete/ с resolution
    response = disp_client.post(f"/api/v1/tickets/{ticket_id}/status/", {"status": "done"})
    assert response.status_code == 409

    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "сделано"})
    # закрытие без оценки заявителя
    response = disp_client.post(f"/api/v1/tickets/{ticket_id}/status/", {"status": "closed"})
    assert response.status_code == 409


def test_dispatcher_can_still_move_within_his_powers(
    auth, applicant, executor, dispatcher, ticket_payload
):
    app_client, disp_client = auth(applicant), auth(dispatcher)
    ticket_id = create_ticket(app_client, ticket_payload)["id"]
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    response = disp_client.post(
        f"/api/v1/tickets/{ticket_id}/status/",
        {"status": "in_progress", "comment": "работы начаты по телефону"},
    )
    assert response.status_code == 200
    assert response.data["status"] == TicketStatus.IN_PROGRESS


# --- 4. Через связи не утекают темы чужих заявок ---


def test_link_hides_foreign_ticket_title_from_applicant(
    auth, applicant, other_applicant, dispatcher, ticket_payload
):
    mine = create_ticket(auth(applicant), ticket_payload)["id"]
    foreign = create_ticket(auth(other_applicant), ticket_payload)["id"]

    auth(dispatcher).post(
        f"/api/v1/tickets/{mine}/links/", {"target_id": foreign, "kind": "related"}
    )

    links = auth(applicant).get(f"/api/v1/tickets/{mine}/links/").data
    assert links[0]["target_number"]  # номер виден — по нему можно сослаться
    assert links[0]["target_title"] is None  # тема чужой заявки — нет

    staff_links = auth(dispatcher).get(f"/api/v1/tickets/{mine}/links/").data
    assert staff_links[0]["target_title"]
