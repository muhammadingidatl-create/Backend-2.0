"""Интеграция с Keycloak по OIDC (схема BFF).

Браузер никогда не видит токены Keycloak: бэкенд обменивает `code` на токены,
проверяет подпись по JWKS и заводит обычную сессию Django (`sessionid`, HttpOnly).
Дальше API работает по сессионной куке — токены остаются на сервере.

Keycloak отвечает на вопрос «кто ты» (аутентификация).
Кто что может — по-прежнему решаем мы: роли лежат в нашей БД, права проверяют
`apps/users/permissions.py` и сервисы заявок. Роли из Keycloak при каждом входе
синхронизируются в локальные, чтобы админ мог управлять доступом из одного места.
"""

import logging

from django.utils import timezone
from mozilla_django_oidc.auth import OIDCAuthenticationBackend

from .models import Role, RoleCode, UserStatus

logger = logging.getLogger(__name__)

#: Клейм, в котором Keycloak отдаёт роли realm (см. protocolMapper в realm-helpdesk.json).
ROLES_CLAIM = "realm_roles"

#: Роли Keycloak, которые нас не касаются: приходят в realm_access по умолчанию.
IGNORED_ROLES = {
    "offline_access",
    "uma_authorization",
    "default-roles-helpdesk",
}

KNOWN_ROLE_CODES = {code for code, _ in RoleCode.choices}


def extract_roles(claims):
    """Достаём роли из клеймов, поддерживая оба формата Keycloak."""
    raw = claims.get(ROLES_CLAIM)
    if raw is None:
        raw = (claims.get("realm_access") or {}).get("roles", [])
    if isinstance(raw, str):
        raw = [raw]
    return {role for role in raw or [] if role not in IGNORED_ROLES and role in KNOWN_ROLE_CODES}


def full_name_from_claims(claims):
    name = (claims.get("name") or "").strip()
    if name:
        return name[:150]
    parts = [claims.get("given_name") or "", claims.get("family_name") or ""]
    return " ".join(part for part in parts if part).strip()[:150]


class HelpdeskOIDCBackend(OIDCAuthenticationBackend):
    """Связывает пользователя Keycloak с локальной учётной записью."""

    def filter_users_by_claims(self, claims):
        """Ищем по email — он же username в нашем realm."""
        email = (claims.get("email") or "").strip().lower()
        if not email:
            return self.UserModel.objects.none()
        return self.UserModel.objects.filter(email__iexact=email)

    def verify_claims(self, claims):
        """Без email связать учётки невозможно — заявки ссылаются на локального юзера."""
        return bool(claims.get("email"))

    def create_user(self, claims):
        """Just-in-time provisioning: первый вход заводит локальный профиль.

        Учётка создаётся в статусе `pending_approval`: сам факт наличия аккаунта
        в Keycloak не даёт доступа к заявкам, пока админ не подтвердил человека.
        Исключение — роли службы АХО, выданные в Keycloak осознанно.
        """
        email = claims["email"].strip().lower()
        roles = extract_roles(claims)

        user = self.UserModel.objects.create_user(
            email=email,
            username=claims.get("preferred_username", email)[:150],
            full_name=full_name_from_claims(claims),
            status=UserStatus.PENDING_APPROVAL,
        )
        user.set_unusable_password()  # пароль живёт в Keycloak, не у нас
        user.save(update_fields=["password"])
        self._sync_roles(user, roles)
        self._auto_approve_staff(user, roles)
        logger.info("OIDC: создан локальный профиль для %s, роли %s", email, roles)
        return user

    def update_user(self, user, claims):
        """Каждый вход обновляет профиль и роли — отзыв роли действует сразу."""
        roles = extract_roles(claims)
        full_name = full_name_from_claims(claims)
        if full_name and user.full_name != full_name:
            user.full_name = full_name
            user.save(update_fields=["full_name"])
        self._sync_roles(user, roles)
        self._auto_approve_staff(user, roles)
        return user

    # --- вспомогательное ---

    def _sync_roles(self, user, role_codes):
        """Локальные роли приводим к тому, что пришло из Keycloak.

        Пустой список — это не «нет данных», а «ролей больше нет»: сотрудника
        уволили или перевели. Раньше такой случай пропускался, и человек
        сохранял доступ после снятия ролей в Keycloak.
        """
        user.roles.set(Role.objects.filter(code__in=role_codes))

    def _auto_approve_staff(self, user, role_codes):
        """Роль службы АХО в Keycloak — это и есть подтверждение админом."""
        staff = role_codes - {RoleCode.GUEST}
        if staff and not user.is_approved:
            user.status = UserStatus.ACTIVE
            user.approved_at = timezone.now()
            user.save(update_fields=["status", "approved_at"])
