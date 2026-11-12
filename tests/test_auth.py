"""Аутентификация, регистрация, согласия и администрирование учётных записей."""

import pytest

from apps.users.models import RoleCode, User, UserStatus

pytestmark = pytest.mark.django_db

PASSWORD = "Bootcamp2026!"
REGISTER = "/api/v1/auth/register/"
LOGIN = "/api/v1/auth/login/"


def register_payload(**overrides):
    payload = {
        "email": "newbie@campus.ru",
        "full_name": "Новичок Новиков",
        "password": "VeryStrongPass2026!",
        "consent_accepted": True,
    }
    payload.update(overrides)
    return payload


# --- регистрация ---


def test_register_creates_pending_guest(api, consent):
    response = api.post(REGISTER, register_payload(), format="json")
    assert response.status_code == 201, response.data

    user = User.objects.get(email="newbie@campus.ru")
    assert user.status == UserStatus.PENDING_APPROVAL
    assert user.role_codes == {RoleCode.GUEST}
    # согласие зафиксировано вместе с версией
    assert user.consents.get().consent_version == consent


def test_register_without_consent_is_rejected(api, consent):
    response = api.post(REGISTER, register_payload(consent_accepted=False), format="json")
    assert response.status_code == 400
    assert response.data["code"] == "CONSENT_REQUIRED"


def test_register_rejects_weak_password(api, consent):
    response = api.post(REGISTER, register_payload(password="12345"), format="json")
    assert response.status_code == 400
    assert response.data["code"] == "VALIDATION_ERROR"
    assert "password" in response.data["errors"]


def test_register_rejects_duplicate_email(api, consent, applicant):
    response = api.post(REGISTER, register_payload(email=applicant.email), format="json")
    assert response.status_code == 400
    assert "email" in response.data["errors"]


# --- вход ---


def test_login_returns_tokens_roles_and_profile(api, applicant):
    response = api.post(LOGIN, {"email": applicant.email, "password": PASSWORD})
    assert response.status_code == 200
    assert {"access", "refresh", "user"} <= set(response.data)
    assert response.data["user"]["role_codes"] == ["employee"]


def test_jwt_carries_roles_and_status(api, dispatcher):
    from rest_framework_simplejwt.tokens import AccessToken

    response = api.post(LOGIN, {"email": dispatcher.email, "password": PASSWORD})
    token = AccessToken(response.data["access"])
    assert token["roles"] == ["dispatcher"]
    assert token["status"] == "active"
    assert token["email"] == dispatcher.email


def test_login_with_wrong_password(api, applicant):
    response = api.post(LOGIN, {"email": applicant.email, "password": "wrong"})
    assert response.status_code == 401
    assert response.data["code"] == "AUTHENTICATION_REQUIRED"


def test_login_of_unknown_user(api, db):
    response = api.post(LOGIN, {"email": "ghost@campus.ru", "password": PASSWORD})
    assert response.status_code == 401


def test_pending_user_cannot_login(api, pending_user):
    response = api.post(LOGIN, {"email": pending_user.email, "password": PASSWORD})
    assert response.status_code == 403
    assert response.data["code"] == "USER_NOT_APPROVED"


def test_blocked_user_cannot_login(api, blocked_user):
    response = api.post(LOGIN, {"email": blocked_user.email, "password": PASSWORD})
    assert response.status_code == 403
    assert response.data["code"] == "USER_BLOCKED"


# --- защита endpoint'ов ---


def test_protected_endpoint_without_token(api):
    response = api.get("/api/v1/auth/me/")
    assert response.status_code == 401
    assert response.data["code"] == "AUTHENTICATION_REQUIRED"


def test_protected_endpoint_with_garbage_token(api):
    api.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
    assert api.get("/api/v1/auth/me/").status_code == 401


def test_token_of_blocked_user_stops_working(auth, applicant, admin_user):
    """Блокировка действует немедленно, даже если токен ещё не истёк."""
    client = auth(applicant)
    assert client.get("/api/v1/auth/me/").status_code == 200

    auth(admin_user).post(f"/api/v1/users/{applicant.id}/block/")

    response = client.get("/api/v1/auth/me/")
    assert response.status_code == 403
    assert response.data["code"] == "USER_BLOCKED"


def test_me_returns_profile(auth, applicant):
    response = auth(applicant).get("/api/v1/auth/me/")
    assert response.status_code == 200
    assert response.data["email"] == applicant.email
    assert response.data["status"] == "active"


# --- refresh / logout ---


def test_refresh_issues_new_access_token(api, applicant):
    tokens = api.post(LOGIN, {"email": applicant.email, "password": PASSWORD}).data
    response = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]})
    assert response.status_code == 200
    assert "access" in response.data


def test_logout_blacklists_refresh_token(api, applicant, auth):
    tokens = api.post(LOGIN, {"email": applicant.email, "password": PASSWORD}).data
    client = auth(applicant)

    assert client.post("/api/v1/auth/logout/", {"refresh": tokens["refresh"]}).status_code == 205

    response = api.post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]})
    assert response.status_code == 401


def test_change_password_requires_correct_old_one(auth, applicant):
    client = auth(applicant)
    assert (
        client.post(
            "/api/v1/auth/password/", {"old_password": "wrong", "new_password": "NewPass2026!"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/password/",
            {"old_password": PASSWORD, "new_password": "NewPass2026!"},
        ).status_code
        == 204
    )

    applicant.refresh_from_db()
    assert applicant.check_password("NewPass2026!")


# --- согласия ---


def test_current_consent_is_public(api, consent):
    response = api.get("/api/v1/consent/current/")
    assert response.status_code == 200
    assert response.data["version"] == "1.0"


def test_user_accepts_new_consent_version(auth, applicant, consent):
    response = auth(applicant).post("/api/v1/consent/accept/", {"accepted": True})
    assert response.status_code == 200
    assert applicant.consents.count() == 1


# --- администрирование учётных записей ---


def test_admin_approves_user_and_grants_role(auth, admin_user, pending_user):
    response = auth(admin_user).post(
        f"/api/v1/users/{pending_user.id}/approve/", {"role": "executor"}
    )
    assert response.status_code == 200
    assert response.data["status"] == "active"

    pending_user.refresh_from_db()
    assert pending_user.is_approved
    assert pending_user.approved_by == admin_user
    assert "executor" in pending_user.role_codes


def test_approved_user_can_login(api, auth, admin_user, pending_user):
    auth(admin_user).post(f"/api/v1/users/{pending_user.id}/approve/", {"role": "employee"})
    response = api.post(LOGIN, {"email": pending_user.email, "password": PASSWORD})
    assert response.status_code == 200


def test_dispatcher_cannot_approve_user(auth, dispatcher, pending_user):
    response = auth(dispatcher).post(f"/api/v1/users/{pending_user.id}/approve/", {})
    assert response.status_code == 403
    assert response.data["code"] == "PERMISSION_DENIED"


def test_applicant_cannot_list_users(auth, applicant):
    assert auth(applicant).get("/api/v1/users/").status_code == 403


def test_gdpr_delete_anonymizes_profile(auth, admin_user, applicant):
    user_id = applicant.id
    response = auth(admin_user).delete(f"/api/v1/users/{user_id}/gdpr-delete/")
    assert response.status_code == 200

    applicant.refresh_from_db()
    assert applicant.status == UserStatus.DELETED
    assert applicant.full_name == "Удалённый пользователь"
    assert "@anonymized.invalid" in applicant.email
    assert applicant.role_codes == set()
    assert not applicant.is_active


def test_gdpr_delete_keeps_tickets(auth, admin_user, applicant, ticket_payload):
    """Обезличивание не должно уносить с собой заявки пользователя."""
    from apps.tickets.models import Ticket

    auth(applicant).post("/api/v1/tickets/", ticket_payload, format="json")
    auth(admin_user).delete(f"/api/v1/users/{applicant.id}/gdpr-delete/")
    assert Ticket.objects.filter(applicant_id=applicant.id).count() == 1


def test_error_response_follows_problem_details(api):
    response = api.get("/api/v1/auth/me/")
    assert response["Content-Type"].startswith("application/problem+json")
    assert set(response.data) >= {"type", "title", "status", "detail", "code", "retryable"}
    assert response.data["retryable"] is False


def test_login_is_rate_limited(api, applicant):
    """Перебор паролей упирается в ограничение частоты запросов."""
    codes = [
        api.post(LOGIN, {"email": applicant.email, "password": "wrong"}).status_code
        for _ in range(11)
    ]
    assert codes.count(401) == 10
    assert codes[-1] == 429
