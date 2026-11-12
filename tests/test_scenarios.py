"""Чек-лист из ТЗ: позитивные и негативные сценарии."""

import pytest

pytestmark = pytest.mark.django_db


def create_ticket(client, payload):
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data["id"]


# --- аутентификация ---


def test_login_returns_tokens(api, applicant):
    response = api.post(
        "/api/v1/auth/login/",
        {"email": applicant.email, "password": "Bootcamp2026!"},
    )
    assert response.status_code == 200
    assert "access" in response.data


def test_login_with_wrong_password_fails(api, applicant):
    response = api.post("/api/v1/auth/login/", {"email": applicant.email, "password": "nope"})
    assert response.status_code == 401


def test_protected_endpoint_requires_auth(api):
    assert api.get("/api/v1/tickets/").status_code == 401


# --- жизненный цикл заявки ---


def test_full_happy_path(auth, applicant, executor, dispatcher, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)

    disp_client = auth(dispatcher)
    response = disp_client.post(
        f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id}
    )
    assert response.status_code == 200, response.data
    assert response.data["status"] == "assigned"

    exec_client = auth(executor)
    assert exec_client.post(f"/api/v1/tickets/{ticket_id}/start/").data["status"] == (
        "in_progress"
    )
    response = exec_client.post(
        f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "Заменил прокладку"}
    )
    assert response.data["status"] == "done"

    response = app_client.post(
        f"/api/v1/tickets/{ticket_id}/confirm/", {"rating": 5, "comment": "Спасибо"}
    )
    assert response.status_code == 200
    assert response.data["status"] == "closed"
    assert response.data["rating"] == 5
    # история пишется на каждом шаге
    assert len(response.data["history"]) == 5


def test_reopen_allowed_once(auth, applicant, executor, dispatcher, ticket_payload):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "Готово"})

    response = app_client.post(
        f"/api/v1/tickets/{ticket_id}/reopen/", {"reason": "Кран снова течёт"}
    )
    assert response.status_code == 200
    assert response.data["status"] == "reopened"
    assert response.data["reopen_count"] == 1

    # второй круг: доводим до done и пробуем переоткрыть снова
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "Точно готово"})
    response = app_client.post(f"/api/v1/tickets/{ticket_id}/reopen/", {"reason": "Опять"})
    assert response.status_code == 409


def test_executor_reject_requires_reason_and_returns_to_pool(
    auth, applicant, executor, dispatcher, ticket_payload
):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    assert exec_client.post(f"/api/v1/tickets/{ticket_id}/reject/", {}).status_code == 400

    response = exec_client.post(
        f"/api/v1/tickets/{ticket_id}/reject/", {"reason": "Нужен доступ в подвал"}
    )
    assert response.status_code == 200
    assert response.data["status"] == "new"
    assert response.data["assignee"] is None


def test_complete_requires_resolution(auth, applicant, executor, dispatcher, ticket_payload):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    assert exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {}).status_code == 400


def test_confirm_requires_rating(auth, applicant, executor, dispatcher, ticket_payload):
    app_client, disp_client, exec_client = auth(applicant), auth(dispatcher), auth(executor)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})
    exec_client.post(f"/api/v1/tickets/{ticket_id}/start/")
    exec_client.post(f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "ок"})
    assert app_client.post(f"/api/v1/tickets/{ticket_id}/confirm/", {}).status_code == 400


def test_invalid_transition_is_rejected(auth, applicant, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)
    # новая заявка не может быть сразу завершена
    response = app_client.post(
        f"/api/v1/tickets/{ticket_id}/complete/", {"resolution": "как будто сделал"}
    )
    assert response.status_code in (403, 409)


def test_cancel_and_no_actions_after(auth, applicant, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)
    response = app_client.post(
        f"/api/v1/tickets/{ticket_id}/cancel/", {"reason": "Уже починили сами"}
    )
    assert response.status_code == 200
    assert response.data["status"] == "cancelled"
    assert app_client.post(f"/api/v1/tickets/{ticket_id}/cancel/", {}).status_code == 409


def test_edit_ticket(auth, applicant, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)
    response = app_client.patch(
        f"/api/v1/tickets/{ticket_id}/", {"title": "Течёт кран, стало хуже"}
    )
    assert response.status_code == 200
    assert response.data["title"] == "Течёт кран, стало хуже"


def test_comments(auth, applicant, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)
    response = app_client.post(f"/api/v1/tickets/{ticket_id}/comments/", {"text": "Лужа растёт"})
    assert response.status_code == 201
    assert app_client.get(f"/api/v1/tickets/{ticket_id}/comments/").data[0]["text"] == (
        "Лужа растёт"
    )


def test_internal_comment_hidden_from_applicant(
    auth, applicant, executor, dispatcher, ticket_payload
):
    app_client, disp_client = auth(applicant), auth(dispatcher)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(
        f"/api/v1/tickets/{ticket_id}/comments/",
        {"text": "Материалов нет на складе", "is_internal": True},
    )
    assert app_client.get(f"/api/v1/tickets/{ticket_id}/comments/").data == []
    assert len(disp_client.get(f"/api/v1/tickets/{ticket_id}/comments/").data) == 1


# --- RBAC ---


def test_applicant_cannot_assign_executor(auth, applicant, executor, ticket_payload):
    app_client = auth(applicant)
    ticket_id = create_ticket(app_client, ticket_payload)
    response = app_client.post(
        f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id}
    )
    assert response.status_code == 403
    assert response.data["code"] == "PERMISSION_DENIED"


def test_applicant_cannot_see_foreign_ticket(auth, applicant, other_applicant, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)
    stranger = auth(other_applicant)
    assert stranger.get(f"/api/v1/tickets/{ticket_id}/").status_code == 404
    assert stranger.get("/api/v1/tickets/").data["count"] == 0


def test_executor_cannot_touch_ticket_of_another_executor(
    auth, applicant, executor, make_user, dispatcher, ticket_payload
):
    from apps.users.models import RoleCode

    other_executor = make_user("exec2@campus.ru", RoleCode.EXECUTOR)
    app_client, disp_client = auth(applicant), auth(dispatcher)
    ticket_id = create_ticket(app_client, ticket_payload)
    disp_client.post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    response = auth(other_executor).post(f"/api/v1/tickets/{ticket_id}/start/")
    assert response.status_code in (403, 404)


def test_dispatcher_cannot_assign_non_executor(
    auth, applicant, dispatcher, other_applicant, ticket_payload
):
    app_client, disp_client = auth(applicant), auth(dispatcher)
    ticket_id = create_ticket(app_client, ticket_payload)
    response = disp_client.post(
        f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": other_applicant.id}
    )
    assert response.status_code == 400


# --- администрирование ролей ---


def test_admin_grants_and_revokes_role(auth, admin_user, applicant):
    admin_client = auth(admin_user)
    response = admin_client.post(f"/api/v1/users/{applicant.id}/roles/", {"role": "executor"})
    assert response.status_code == 200
    assert "executor" in {role["code"] for role in response.data["roles"]}

    response = admin_client.delete(f"/api/v1/users/{applicant.id}/roles/executor/")
    assert response.status_code == 200
    assert "executor" not in {role["code"] for role in response.data["roles"]}


def test_non_admin_cannot_manage_roles(auth, dispatcher, applicant):
    response = auth(dispatcher).post(f"/api/v1/users/{applicant.id}/roles/", {"role": "executor"})
    assert response.status_code == 403


# --- валидация и 404 ---


def test_invalid_payload_rejected(auth, applicant):
    response = auth(applicant).post(
        "/api/v1/tickets/", {"title": "кран", "description": ""}, format="json"
    )
    assert response.status_code == 400
    assert response.data["code"] == "VALIDATION_ERROR"


def test_unknown_resource_returns_404(auth, applicant):
    response = auth(applicant).get("/api/v1/tickets/999999/")
    assert response.status_code == 404
    assert response.data["code"] == "NOT_FOUND"
