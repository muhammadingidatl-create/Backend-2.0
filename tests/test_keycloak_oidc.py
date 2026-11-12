"""Интеграция с Keycloak: маппинг клеймов на локальные учётки и сессионный вход.

Живой Keycloak здесь не нужен: проверяем нашу половину контракта — что мы
делаем с клеймами, которые он присылает. Реальная связка проверяется скриптом
`scripts/keycloak_check.sh` на поднятом контейнере.
"""

import pytest

from apps.users.models import RoleCode, User, UserStatus
from apps.users.oidc import HelpdeskOIDCBackend, extract_roles, full_name_from_claims

pytestmark = pytest.mark.django_db


def claims(**overrides):
    payload = {
        "sub": "b7e1f0a2-0000-4000-8000-000000000001",
        "email": "newbie@campus.ru",
        "preferred_username": "newbie@campus.ru",
        "name": "Новичок Новиков",
        "realm_roles": ["guest", "offline_access", "uma_authorization"],
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def backend():
    return HelpdeskOIDCBackend()


# --- разбор клеймов ---


def test_extract_roles_filters_keycloak_internals():
    assert extract_roles(claims()) == {"guest"}


def test_extract_roles_supports_realm_access_format():
    payload = {"realm_access": {"roles": ["dispatcher", "offline_access"]}}
    assert extract_roles(payload) == {"dispatcher"}


def test_extract_roles_ignores_unknown_roles():
    """Роль, которой нет в нашей модели, не должна попадать в БД."""
    assert extract_roles(claims(realm_roles=["executor", "some-other-app-role"])) == {"executor"}


def test_full_name_falls_back_to_given_and_family_name():
    payload = claims(name="", given_name="Анна", family_name="Сидорова")
    assert full_name_from_claims(payload) == "Анна Сидорова"


# --- создание локального профиля ---


def test_first_login_creates_pending_local_user(backend, roles):
    user = backend.create_user(claims())

    assert user.email == "newbie@campus.ru"
    assert user.full_name == "Новичок Новиков"
    assert user.status == UserStatus.PENDING_APPROVAL
    assert user.role_codes == {RoleCode.GUEST}
    # пароль живёт в Keycloak, локально его быть не должно
    assert not user.has_usable_password()


def test_staff_role_from_keycloak_activates_account(backend, roles):
    """Роль службы АХО выдаётся в Keycloak осознанно — это и есть подтверждение."""
    user = backend.create_user(claims(email="disp@campus.ru", realm_roles=["dispatcher"]))

    assert user.status == UserStatus.ACTIVE
    assert user.approved_at is not None
    assert user.is_dispatcher


def test_repeat_login_updates_roles(backend, roles):
    user = backend.create_user(claims())
    assert user.role_codes == {RoleCode.GUEST}

    backend.update_user(user, claims(realm_roles=["executor"]))

    user.refresh_from_db()
    assert user.role_codes == {RoleCode.EXECUTOR}


def test_role_revoked_in_keycloak_disappears_locally(backend, roles):
    """Отзыв роли в Keycloak должен убирать доступ у нас при следующем входе."""
    user = backend.create_user(claims(realm_roles=["dispatcher", "executor"]))
    assert user.role_codes == {RoleCode.DISPATCHER, RoleCode.EXECUTOR}

    backend.update_user(user, claims(realm_roles=["executor"]))

    user.refresh_from_db()
    assert user.role_codes == {RoleCode.EXECUTOR}
    assert not user.is_dispatcher


def test_existing_local_user_is_matched_by_email(backend, applicant):
    found = backend.filter_users_by_claims(claims(email=applicant.email.upper()))
    assert list(found) == [applicant]


def test_claims_without_email_are_rejected(backend):
    assert backend.verify_claims(claims(email="")) is False
    assert backend.verify_claims(claims()) is True


def test_user_is_not_duplicated_on_second_login(backend, roles):
    backend.create_user(claims())
    found = backend.filter_users_by_claims(claims())
    assert found.count() == 1
    assert User.objects.filter(email="newbie@campus.ru").count() == 1


# --- сессионный доступ к API ---


def test_session_login_gives_access_to_api(client, applicant):
    """После OIDC-колбэка пользователь ходит по сессионной куке, без токена."""
    client.force_login(applicant)
    response = client.get("/api/v1/auth/me/")
    assert response.status_code == 200
    assert response.json()["email"] == applicant.email


def test_session_of_blocked_user_is_rejected(client, applicant, admin_user, auth):
    client.force_login(applicant)
    auth(admin_user).post(f"/api/v1/users/{applicant.id}/block/")

    response = client.get("/api/v1/auth/me/")
    assert response.status_code == 403
    assert response.json()["code"] == "USER_BLOCKED"


def test_unsafe_request_by_session_requires_csrf(client, applicant, ticket_payload):
    """Сессионная кука без CSRF-токена не должна давать делать POST."""
    from django.test import Client

    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(applicant)

    response = csrf_client.post("/api/v1/tickets/", ticket_payload)
    assert response.status_code == 403

    token = csrf_client.get("/api/v1/auth/csrf/").json()["csrftoken"]
    response = csrf_client.post("/api/v1/tickets/", ticket_payload, HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 201


def test_csrf_endpoint_sets_cookie(client):
    response = client.get("/api/v1/auth/csrf/")
    assert response.status_code == 200
    assert "csrftoken" in response.cookies


def test_logout_clears_session(client, applicant):
    client.force_login(applicant)
    assert client.get("/api/v1/auth/me/").status_code == 200

    # DRF требует CSRF-токен на любой небезопасный запрос по сессии — как в браузере
    token = client.get("/api/v1/auth/csrf/").json()["csrftoken"]
    response = client.post(
        "/api/v1/auth/logout/", content_type="application/json", HTTP_X_CSRFTOKEN=token
    )
    assert response.status_code == 205
    assert client.get("/api/v1/auth/me/").status_code == 401
