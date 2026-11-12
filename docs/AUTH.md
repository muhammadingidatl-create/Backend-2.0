# Авторизация и управление доступом

Модуль `apps/users`. Отвечает: аутентификация, регистрация с согласием,
жизненный цикл учётной записи, RBAC, административные операции над пользователями.

## Механизм

JWT (`djangorestframework-simplejwt`), пара access/refresh. Keycloak в MVP не берём:
он тянет отдельный контейнер, realm, JWKS-валидацию и синхронизацию ролей — под
буткемп это неоправданно. Точка интеграции изолирована в `LoginSerializer` и
`IsApprovedUser`, поэтому замена на Keycloak позже не заденет бизнес-логику.

- access — 60 минут, refresh — 7 дней (`JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS`);
- ротация refresh + чёрный список: старый refresh после обновления недействителен;
- в payload access-токена лежат `email`, `uid`, `status`, `roles`;
- вход ограничен по частоте: 10 попыток/мин, регистрация — 5/мин.

**Токен — не единственный источник правды.** Роли и статус проверяются по БД на
каждом запросе (`IsApprovedUser`), поэтому блокировка и отзыв роли действуют
немедленно, не дожидаясь истечения токена.

## Жизненный цикл учётной записи

```
POST /auth/register/        ┌──────────────────┐
────────────────────────>   │ pending_approval │ вход запрещён: 403 USER_NOT_APPROVED
   роль guest, согласие     └────────┬─────────┘
                                     │ POST /users/{id}/approve/ {role}  (админ)
                                     ▼
                             ┌──────────────┐
                             │    active    │  вход разрешён
                             └───┬──────┬───┘
        POST /users/{id}/block/  │      │  DELETE /users/{id}/gdpr-delete/
                                 ▼      ▼
                          ┌─────────┐ ┌──────────┐
                          │ blocked │ │ deleted  │ профиль обезличен, заявки целы
                          └─────────┘ └──────────┘
```

## Endpoint'ы

| Метод | Путь | Доступ | Назначение |
|---|---|---|---|
| POST | `/api/v1/auth/register/` | публичный | регистрация: роль `guest`, статус `pending_approval`, обязательное согласие |
| POST | `/api/v1/auth/login/` | публичный | `{email, password}` → `{access, refresh, user}` |
| POST | `/api/v1/auth/refresh/` | публичный | обновление access (refresh ротируется) |
| POST | `/api/v1/auth/verify/` | публичный | проверка валидности токена |
| POST | `/api/v1/auth/logout/` | авторизованный | отзыв refresh через чёрный список |
| GET/PATCH | `/api/v1/auth/me/` | авторизованный | профиль и его редактирование |
| POST | `/api/v1/auth/password/` | авторизованный | смена пароля |
| GET | `/api/v1/consent/current/` | публичный | актуальная версия согласия |
| POST | `/api/v1/consent/accept/` | авторизованный | принять новую версию согласия |
| GET | `/api/v1/users/` | служба АХО | список пользователей, фильтры по роли и статусу |
| POST | `/api/v1/users/{id}/approve/` | админ | подтвердить учётку + выдать роль |
| POST | `/api/v1/users/{id}/block/` | админ | заблокировать |
| POST | `/api/v1/users/{id}/roles/` | админ | выдать роль |
| DELETE | `/api/v1/users/{id}/roles/{code}/` | админ | отозвать роль |
| DELETE | `/api/v1/users/{id}/gdpr-delete/` | админ | обезличить профиль |
| GET | `/api/v1/roles/` | авторизованный | справочник ролей |

## Роли

Заявители: `guest`, `employee`, `peer`, `tenant`, `security`.
Служба АХО: `executor`, `dispatcher`, `manager`, `admin`.

Роли — таблица `users_role` + M2M, поэтому у человека их может быть несколько
(исполнитель тоже подаёт заявки). Справочник наполняется миграцией
`0004_seed_roles`, а не демо-данными: без роли `guest` не работает регистрация.

Классы прав в `apps/users/permissions.py`: `IsApprovedUser` (глобальный
по умолчанию), `IsAdmin`, `IsDispatcherOrAdmin`, `IsStaffRole`.
Контекстные проверки («своя ли это заявка») живут в `apps/tickets/permissions.py`
и в сервисах — роль сама по себе доступа к чужому объекту не даёт.

## Согласие на обработку персональных данных

`ConsentVersion` (версия + текст + дата вступления) и `ConsentAcceptance`
(кто, какую версию, когда принял). Регистрация без `consent_accepted: true`
отклоняется с кодом `CONSENT_REQUIRED`. При выпуске новой версии текста старые
акцепты сохраняются — видно, кто что подписывал.

## Коды ошибок авторизации

| HTTP | code | Когда |
|---|---|---|
| 400 | `CONSENT_REQUIRED` | регистрация без согласия |
| 400 | `VALIDATION_ERROR` | слабый пароль, занятый email |
| 401 | `AUTHENTICATION_REQUIRED` | нет токена, битый токен, неверный пароль |
| 403 | `USER_NOT_APPROVED` | учётка ещё не подтверждена админом |
| 403 | `USER_BLOCKED` | учётка заблокирована |
| 403 | `PERMISSION_DENIED` | роли не хватает для операции |
| 429 | `THROTTLED` | превышен лимит попыток входа |

Формат ответа — Problem Details (RFC 7807), `Content-Type: application/problem+json`.

## Тесты

`tests/test_auth.py` — 27 сценариев: регистрация (в т.ч. без согласия, со слабым
паролем, с занятым email), вход, содержимое JWT, отказы для pending/blocked,
доступ без токена и с мусорным токеном, немедленное действие блокировки,
refresh, logout с чёрным списком, смена пароля, согласия, approve/block/роли,
GDPR-обезличивание с сохранением заявок, лимит попыток входа.

```bash
pytest tests/test_auth.py
```

---

# Вход через Keycloak (схема BFF)

Режим включается переменной `AUTH_MODE`:

| Значение | Что работает |
|---|---|
| `local` | свой вход по email+паролю, выдаётся JWT (по умолчанию, Keycloak не нужен) |
| `keycloak` | вход только через Keycloak, сессия Django; локальные `login/register` не поднимаются |
| `both` | оба способа одновременно |

## Как это работает

```
Браузер                  Наш бэкенд                       Keycloak
   │  GET /oidc/authenticate/ │                                │
   │─────────────────────────>│── redirect на форму входа ────>│
   │<──────────────── пользователь вводит логин/пароль ────────│
   │  GET /oidc/callback/?code=… ──────>│                      │
   │                          │── обмен code на токены ───────>│
   │                          │<── id_token + access_token ────│
   │                          │  проверка подписи по JWKS      │
   │                          │  create/update локального юзера│
   │                          │  синхронизация ролей           │
   │<── Set-Cookie: sessionid (HttpOnly) ──┤                   │
   │                          │                                │
   │  дальше API — по сессионной куке, токены остаются на сервере
```

**Токены Keycloak браузеру не отдаются.** Фронт работает по обычной сессионной
куке `HttpOnly`, поэтому XSS не может их украсть — в отличие от схемы с JWT в
`localStorage`.

Разделение обязанностей: Keycloak отвечает «кто ты», авторизуем по-прежнему мы.
Роли лежат в нашей БД и синхронизируются из клейма `realm_roles` при каждом входе,
поэтому отзыв роли в Keycloak действует со следующего входа, а блокировка
учётки у нас — немедленно.

## Запуск

```bash
docker compose up --build          # поднимет Postgres, Keycloak и API
python manage.py migrate
AUTH_MODE=keycloak python manage.py runserver   # если запускаете API локально
```

- Keycloak: http://localhost:8080 (админка `admin` / `admin`)
- Realm `helpdesk` импортируется автоматически из `deploy/keycloak/realm-helpdesk.json`
- Вход в приложение: http://localhost:8000/oidc/authenticate/

Пользователи realm (пароль у всех `Bootcamp2026!`):

| Email | Кто | Роль в Keycloak |
|---|---|---|
| `jabrail@campus.ru` | Джабраил Темурзиев | `admin` |
| `tamerlan@campus.ru` | Тамерлан Баркинхоев | `dispatcher` |
| `bers@campus.ru` | Берс Барахоев | `executor` |
| `yasmina@campus.ru` | Ясмина Бекова | `manager` |
| `hadi@campus.ru` | Хади Хамхоева | `employee` |
| `guest@campus.ru` | Гость Кампуса | `guest` — не подтверждён, показывает отказ доступа |

## Проверка связки

```bash
python scripts/keycloak_check.py
```

Скрипт повторяет браузерный поток без браузера: идёт на `/oidc/authenticate/`,
отправляет форму входа Keycloak, ловит callback, получает сессию и дёргает API.
Проверяет 9 пунктов, включая маппинг ролей и отказ неподтверждённому `guest`.

## CSRF

При работе по сессии DRF требует CSRF-токен на каждый небезопасный запрос.
Фронт должен один раз дёрнуть `GET /api/v1/auth/csrf/`, забрать `csrftoken`
и слать его заголовком `X-CSRFToken`. Если фронт живёт на другом origin —
добавьте его в `CSRF_TRUSTED_ORIGINS` и включите `credentials: "include"`.

## Что нужно знать про грабли

- **`iss` в токене** должен совпадать с адресом, по которому бэкенд ходит за JWKS.
  Отсюда две переменные: `KEYCLOAK_URL` (что видит браузер) и
  `KEYCLOAK_INTERNAL_URL` (что видит контейнер API). В compose это
  `http://localhost:8080` и `http://keycloak:8080`.
- **Роли в токене** появляются только благодаря protocol mapper `realm roles`
  в realm-файле. Без него `realm_roles` пуст и все входящие получают только `guest`.
- **Куки Keycloak помечены `Secure`.** Браузеры считают `http://localhost`
  доверенным контекстом и принимают их, а строгие HTTP-клиенты — нет
  (в `scripts/keycloak_check.py` флаг снимается вручную).
- **Выход.** `POST /api/v1/auth/logout/` гасит сессию Django и возвращает
  `keycloak_logout_url` — браузер надо увести по нему, иначе SSO-сессия в
  Keycloak останется живой и следующий вход пройдёт без формы.

## Тесты

`tests/test_keycloak_oidc.py` — 16 сценариев без живого Keycloak: разбор клеймов,
фильтрация служебных ролей, JIT-создание профиля в статусе `pending_approval`,
автоактивация для ролей службы, синхронизация и отзыв ролей, поиск по email,
сессионный доступ к API, блокировка, CSRF, выход.
