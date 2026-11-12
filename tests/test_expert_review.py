"""Замечания эксперта по разбору кода — каждое закрыто тестом."""

import pytest
from django.core import mail

from apps.tickets.models import Ticket, TicketNumberSequence
from apps.users.models import RoleCode

pytestmark = pytest.mark.django_db


def create_ticket(client, payload):
    response = client.post("/api/v1/tickets/", payload, format="json")
    assert response.status_code == 201, response.data
    return response.data


# --- 1. Заблокированный пользователь не работает с заявками ---


def test_blocked_user_cannot_use_tickets(auth, applicant, admin_user, ticket_payload):
    """Токен ещё живой, но учётка заблокирована — доступа быть не должно."""
    client = auth(applicant)
    create_ticket(client, ticket_payload)
    auth(admin_user).post(f"/api/v1/users/{applicant.id}/block/")

    assert client.get("/api/v1/tickets/").status_code == 403
    assert client.post("/api/v1/tickets/", ticket_payload, format="json").status_code == 403


def test_pending_user_cannot_use_tickets(api, pending_user):
    """Войти он и так не может; проверяем сам слой прав, минуя аутентификацию."""
    api.force_authenticate(user=pending_user)
    assert api.get("/api/v1/tickets/").status_code == 403


# --- 2. Руководитель только читает ---


def test_manager_can_read_but_not_edit(auth, applicant, manager, ticket_payload):
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    client = auth(manager)

    assert client.get(f"/api/v1/tickets/{ticket_id}/").status_code == 200
    assert (
        client.patch(f"/api/v1/tickets/{ticket_id}/", {"title": "Чужая заявка"}).status_code == 403
    )
    assert client.delete(f"/api/v1/tickets/{ticket_id}/").status_code == 403


# --- 3. Служебные комментарии не видны заявителю ---


def test_internal_comment_hidden_in_ticket_detail(auth, applicant, dispatcher, ticket_payload):
    """Раньше /comments/ фильтровал служебные, а карточка заявки — нет."""
    app_client, disp_client = auth(applicant), auth(dispatcher)
    ticket_id = create_ticket(app_client, ticket_payload)["id"]

    disp_client.post(
        f"/api/v1/tickets/{ticket_id}/comments/",
        {"text": "Материалов нет на складе", "is_internal": True},
    )
    disp_client.post(f"/api/v1/tickets/{ticket_id}/comments/", {"text": "Мастер выехал"})

    detail = app_client.get(f"/api/v1/tickets/{ticket_id}/").data
    texts = [c["text"] for c in detail["comments"]]
    assert texts == ["Мастер выехал"]

    staff_detail = disp_client.get(f"/api/v1/tickets/{ticket_id}/").data
    assert len(staff_detail["comments"]) == 2


# --- 4. Синхронизация ролей снимает роли ---


def test_empty_roles_from_keycloak_revoke_access(applicant, roles):
    """Сотрудника уволили — роли в Keycloak сняли, доступ должен пропасть."""
    from apps.users.oidc import HelpdeskOIDCBackend

    backend = HelpdeskOIDCBackend()
    applicant.roles.set([roles[RoleCode.DISPATCHER]])

    backend.update_user(applicant, {"email": applicant.email, "realm_roles": []})

    applicant.refresh_from_db()
    assert applicant.role_codes == set()
    assert not applicant.is_dispatcher


def test_roles_are_replaced_not_merged(applicant, roles):
    from apps.users.oidc import HelpdeskOIDCBackend

    applicant.roles.set([roles[RoleCode.DISPATCHER]])
    HelpdeskOIDCBackend().update_user(
        applicant, {"email": applicant.email, "realm_roles": ["executor"]}
    )

    applicant.refresh_from_db()
    assert applicant.role_codes == {RoleCode.EXECUTOR}


# --- 5. Исполнитель не видит персональные данные ---


def test_executor_does_not_see_personal_data(auth, executor, applicant):
    row = auth(executor).get("/api/v1/users/").data["results"][0]

    assert "full_name" in row
    assert "email" not in row
    assert "phone" not in row
    assert "telegram_chat_id" not in row


def test_dispatcher_still_sees_contacts(auth, dispatcher, executor):
    row = auth(dispatcher).get("/api/v1/users/?roles__code=executor").data["results"][0]
    assert row["email"] == executor.email


# --- 6. Номера заявок не дублируются ---


def test_ticket_numbers_come_from_sequence(auth, applicant, ticket_payload):
    client = auth(applicant)
    numbers = [create_ticket(client, ticket_payload)["number"] for _ in range(3)]

    assert len(set(numbers)) == 3
    assert TicketNumberSequence.objects.get(year=int(numbers[0][:4])).last_number == 3


def test_sequence_survives_deleted_tickets(auth, applicant, ticket_payload):
    """Номер не переиспользуется, даже если заявку удалили из базы."""
    client = auth(applicant)
    first = create_ticket(client, ticket_payload)["number"]
    Ticket.objects.all().delete()
    second = create_ticket(client, ticket_payload)["number"]

    assert first != second


# --- 7. Заблокированным не уходят письма ---


def test_blocked_user_gets_no_email(
    auth,
    applicant,
    dispatcher,
    admin_user,
    ticket_payload,
    django_capture_on_commit_callbacks,
):
    auth(admin_user).post(f"/api/v1/users/{dispatcher.id}/block/")
    mail.outbox.clear()

    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)

    assert mail.outbox == []


def test_active_user_still_gets_email(
    auth, applicant, dispatcher, ticket_payload, django_capture_on_commit_callbacks
):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        create_ticket(auth(applicant), ticket_payload)

    assert [m.to for m in mail.outbox] == [[dispatcher.email]]


# --- 9. Персональные данные: что видно исполнителю ---


def test_executor_sees_contacts_of_his_ticket_participants(
    auth, applicant, executor, dispatcher, ticket_payload
):
    """Эксперт: исполнитель видит данные диспетчера и создателя своей заявки."""
    ticket_id = create_ticket(auth(applicant), ticket_payload)["id"]
    auth(dispatcher).post(f"/api/v1/tickets/{ticket_id}/assign/", {"assignee_id": executor.id})

    detail = auth(executor).get(f"/api/v1/tickets/{ticket_id}/").data
    assert detail["applicant"]["email"] == applicant.email


def test_executor_does_not_see_contacts_in_user_directory(auth, executor, applicant):
    """Но справочник пользователей контактов ему не отдаёт."""
    row = auth(executor).get("/api/v1/users/").data["results"][0]
    assert "email" not in row
    assert "telegram_chat_id" not in row
