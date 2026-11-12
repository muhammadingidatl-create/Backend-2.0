#!/usr/bin/env python
"""Сквозная проверка связки Keycloak → Django (без браузера).

Повторяет ровно то, что делает браузер в схеме BFF:
  /oidc/authenticate/ → форма входа Keycloak → POST логина → /oidc/callback/?code=…
  → сессионная кука Django → запрос к API по этой куке.

Запуск (Keycloak на :8080, Django на :8000 в режиме AUTH_MODE=keycloak):
    python scripts/keycloak_check.py
"""

import re
import sys

import requests

API = "http://localhost:8000"
KEYCLOAK = "http://localhost:8080"
REALM = "helpdesk"


def check(label, ok, extra=""):
    mark = "OK  " if ok else "FAIL"
    print(f"[{mark}] {label}{(' — ' + extra) if extra else ''}")
    return ok


def _allow_secure_cookies_over_http(session):
    """Браузер считает http://localhost доверенным контекстом и принимает
    куки с флагом Secure. requests строже, поэтому снимаем флаг вручную —
    иначе Keycloak ответит «Cookie not found» на отправку формы входа."""
    for cookie in session.cookies:
        cookie.secure = False


def login(email, password):
    """Проходит authorization code flow и возвращает сессию с кукой Django."""
    session = requests.Session()
    page = session.get(f"{API}/oidc/authenticate/", allow_redirects=True, timeout=15)
    _allow_secure_cookies_over_http(session)
    if "openid-connect/auth" not in page.url and "kc-form-login" not in page.text:
        raise RuntimeError(f"не попали на форму Keycloak: {page.url}")

    match = re.search(r'action="([^"]+)"', page.text)
    if not match:
        raise RuntimeError("на странице Keycloak нет формы входа")
    action = match.group(1).replace("&amp;", "&")

    response = session.post(
        action,
        data={"username": email, "password": password, "credentialId": ""},
        allow_redirects=True,
        timeout=15,
    )
    return session, response


def main():
    results = []

    cfg = requests.get(
        f"{KEYCLOAK}/realms/{REALM}/.well-known/openid-configuration", timeout=10
    ).json()
    results.append(
        check("realm доступен", cfg["issuer"] == f"{KEYCLOAK}/realms/{REALM}", cfg["issuer"])
    )

    # 1. Роли действительно едут в токене (иначе маппинг ролей работать не будет)
    token = requests.post(
        cfg["token_endpoint"],
        data={
            "grant_type": "password",
            "client_id": "helpdesk-backend",
            "client_secret": "helpdesk-backend-secret",
            "username": "tamerlan@campus.ru",
            "password": "Bootcamp2026!",
            "scope": "openid email profile",
        },
        timeout=15,
    ).json()
    results.append(check("выдан access-токен", "access_token" in token, token.get("error", "")))

    userinfo = requests.get(
        cfg["userinfo_endpoint"],
        headers={"Authorization": f"Bearer {token.get('access_token', '')}"},
        timeout=15,
    ).json()
    roles = userinfo.get("realm_roles", [])
    results.append(
        check("роли приходят в userinfo", "dispatcher" in roles, f"realm_roles={roles}")
    )

    # 2. Полный браузерный вход диспетчера
    session, response = login("tamerlan@campus.ru", "Bootcamp2026!")
    results.append(check("callback вернулся в Django", response.url.startswith(API), response.url))
    results.append(check("сессионная кука выдана", "sessionid" in session.cookies))

    me = session.get(f"{API}/api/v1/auth/me/", timeout=15)
    body = me.json() if me.headers.get("content-type", "").startswith("application") else {}
    results.append(check("API отвечает по сессии", me.status_code == 200, str(me.status_code)))
    results.append(
        check(
            "роль из Keycloak доехала в профиль",
            "dispatcher" in body.get("role_codes", []),
            str(body.get("role_codes")),
        )
    )
    results.append(
        check("учётка активирована", body.get("status") == "active", str(body.get("status")))
    )

    # 3. Гость с неподтверждённой учёткой не должен получить доступ к API
    guest_session, _ = login("guest@campus.ru", "Bootcamp2026!")
    guest_me = guest_session.get(f"{API}/api/v1/auth/me/", timeout=15)
    guest_body = guest_me.json() if guest_me.content else {}
    results.append(
        check(
            "guest не подтверждён и не пускается",
            guest_me.status_code == 403 and guest_body.get("code") == "USER_NOT_APPROVED",
            f"{guest_me.status_code} {guest_body.get('code')}",
        )
    )

    print()
    print(f"Итог: {sum(results)}/{len(results)} проверок пройдено")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
