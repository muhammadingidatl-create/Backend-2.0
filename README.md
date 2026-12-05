# 🛡️ Campus Facility Help-Desk — Secure Backend API

An internal service-desk and facility management ticket system built with **Django**, **Django REST Framework**, and **Keycloak (OIDC)**. Engineered with a strong focus on **Application Security (AppSec)**, strict **Role-Based Access Control (RBAC)**, and auditability.

## 🛠️ Tech Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Language** | Python 3.9+ | Core backend development |
| **Framework** | Django 4.2 LTS + DRF 3.15 | REST API, data validation, permissions |
| **Authentication** | Keycloak (OIDC) + Django Sessions / JWT | BFF architecture (tokens never exposed to the browser) |
| **Database** | PostgreSQL (SQLite for local dev) | Relational ticket & audit history storage |
| **API Docs** | drf-spectacular → OpenAPI 3 | Auto-generated Swagger UI (`/api/docs/`) |
| **Testing & SAST** | pytest (117 tests, 91% coverage) + Ruff (`bandit`) | Automated security linting & functional testing |

## 🔒 Security Architecture & Hardening (AppSec Highlights)

This backend was built following secure-by-design principles and passes `python manage.py check --deploy` with zero warnings:

* **Fail-Safe Production Configuration:** When `DJANGO_DEBUG=0`, the application refuses to start if `DJANGO_SECRET_KEY` is missing, `DJANGO_ALLOWED_HOSTS` is empty or contains `*`, or `OIDC_RP_CLIENT_SECRET` is unset when Keycloak is enabled.
* **BFF Authentication & Instant Revocation:** Uses Keycloak OIDC with server-side Django sessions so tokens are never stored in browser `localStorage`. User roles and active status are verified against the DB on every request, making account blocking and role revocation instantaneous.
* **Two-Layer RBAC & Anti-IDOR Protection:** Combines role-level permissions (`IsAdmin`, `IsDispatcherOrAdmin`) with object-level queryset filtering (`get_queryset()`). Unauthorized access to another user's ticket returns `404 Not Found` (preventing ID enumeration) rather than `403 Forbidden`.
* **File Signature Validation:** Uploaded attachments ("before/after" photos) are validated by inspecting actual file magic bytes/signatures rather than trusting the `Content-Type` header (preventing disguised executable uploads).
* **Brute-Force & DoS Mitigation:** Strict rate limiting enforced on authentication endpoints (10 login attempts/min, 5 registrations/min), alongside restricted request body sizes and form field limits.
* **Hardened HTTP Security Headers:** Enforces HTTPS redirects, HSTS, `Secure` cookies, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: same-origin`, and `Cross-Origin-Opener-Policy: same-origin`.
* **Immutable Audit Trail:** `DELETE /tickets/{id}/` never erases records from the database; instead, it transitions the ticket to `cancelled` and logs the action in `StatusHistory`.

## 🚀 Quick Start

### Local Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo        # Seeds roles, lookup tables, and demo users
python manage.py runserver
```

### Docker Compose (PostgreSQL + Keycloak + API)
```bash
docker compose up --build
```

Authentication mode is controlled via `AUTH_MODE`: `local` (built-in password + JWT), `keycloak` (Keycloak OIDC + Django session), or `both`. See [docs/AUTH.md](docs/AUTH.md) for details.

* **API Base URL:** `http://localhost:8000/api/v1/`
* **Keycloak Admin:** `http://localhost:8080` (`admin` / `admin`, realm `helpdesk`)
* **Swagger UI:** `http://localhost:8000/api/docs/`
* **Django Admin:** `http://localhost:8000/admin/`

### Demo Accounts (Password: `Bootcamp2026!`)

| Email | Role | Access Level |
|---|---|---|
| `jabrail@campus.ru` | Admin | Full system & Django Admin access |
| `tamerlan@campus.ru` | Dispatcher | Assigns tickets to technicians |
| `bers@campus.ru` | Technician | Executes assigned work orders |
| `yasmina@campus.ru` | Manager | Analytics & SLA oversight |
| `hadi@campus.ru` | Employee | Submits and closes tickets |
| `guest@campus.ru` | Unapproved Guest | Login blocked with `403 USER_NOT_APPROVED` |

## 📂 Project Structure

```text
config/                 Django settings, root URLs, WSGI/ASGI
apps/
  common/               Base models, unified API exception handler
  users/                Custom User + Role, JWT auth, RBAC permissions
    permissions.py      Role-based permission classes
    management/commands/seed_demo.py
  tickets/
    models.py           Ticket, Comment, StatusHistory, Category, Location
                        + ALLOWED_TRANSITIONS state machine
    services.py         Core business logic & state transitions
    permissions.py      Object-level contextual permissions
    views.py            DRF ViewSets (CRUD + custom actions)
tests/                  117 automated test scenarios (91% coverage)
docs/                   OpenAPI specification & architecture docs
```

**Architectural Rule:** Ticket state changes are exclusively handled inside `apps/tickets/services.py`. Views only parse HTTP requests, services enforce business and security rules, and models handle persistence.

## 🔄 Ticket Lifecycle State Machine

```text
                   ┌──────────── technician rejection ─────────┐
                   ▼                                           │
  created → [new] → [assigned] → [in_progress] → [done] → [closed]
              │          │             │            │
              │          │             │            └─ reopen (max 1x) → [reopened]
              └──────────┴─────────────┴───────────────────────────────→ [cancelled]
```

* Only a **Dispatcher** can assign a ticket (exclusively to users with the **Technician** role).
* Technicians can only modify tickets explicitly assigned to them.
* Rejecting a ticket requires a reason and returns it to the `new` pool.
* Closing a ticket is restricted to the original requester and requires a `1–5` rating.
* Reopening a ticket is allowed only once from the `done` state by the ticket creator.

## ✨ Extended Features Beyond MVP

* **SLA Engine:** Dynamic deadline calculation based on a `Category × Priority` matrix, overdue flags/filters, and automatic recalculation upon reopening.
* **Human-Readable Ticket IDs:** Formatted as `2026-00001` with fast search support.
* **Secure Attachments:** "Before" and "after" image uploads with MIME signature, file size, and count validation.
* **Ticket Linking:** Supports `duplicate`, `related`, and `blocking` relationships.
* **Transactional Notifications:** Email alerts triggered via `transaction.on_commit` with SMTP failure isolation and customizable quiet hours (e.g., `22:00–08:00`).
* **Analytics & Reporting:** Department summaries, technician workload metrics, and CSV exports.

## 🧪 Code Quality & Testing

```bash
ruff check .                                # Linter: pyflakes, isort, bugbear, bandit (SAST)
ruff format .                               # Code formatting
pytest                                      # Run 117 automated tests
coverage run -m pytest && coverage report   # Check test coverage (91%)
```

Pre-commit hooks automatically run linting and formatting checks before every commit (`pre-commit install`).




















# Help-desk АХО кампуса — Backend

Внутренняя система управления заявками на хозяйственные и технические работы.
Backend MVP для буткемпа «Backend-1.0».

## Стек

| Слой | Технология | Почему |
|---|---|---|
| Язык | Python 3.9+ | требование буткемпа |
| Фреймворк | Django 4.2 LTS + DRF 3.15 | быстрый CRUD, валидация, права |
| Аутентификация | Keycloak (OIDC) + сессии Django; JWT для машинных клиентов | схема BFF: токены не попадают в браузер |
| БД | PostgreSQL (SQLite для локальной разработки) | реляционная модель заявок |
| Документация | drf-spectacular → OpenAPI 3 | `/api/docs/` генерируется из кода |
| Тесты | pytest + pytest-django | 21 сценарий из чек-листа ТЗ |

## Запуск

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo        # роли, справочники, 5 демо-пользователей
python manage.py runserver
```

Через Docker (поднимет Postgres, Keycloak и API):

```bash
docker compose up --build
```

Режим входа переключается переменной `AUTH_MODE`: `local` — свой вход по паролю
с JWT (Keycloak не нужен, так гоняются тесты), `keycloak` — вход через Keycloak
с сессией Django, `both` — оба. Подробности и грабли — в [docs/AUTH.md](docs/AUTH.md).

- API: http://localhost:8000/api/v1/
- Keycloak: http://localhost:8080 (`admin` / `admin`), realm `helpdesk`
- Swagger UI: http://localhost:8000/api/docs/
- Django admin: http://localhost:8000/admin/

Демо-пользователи (пароль у всех `Bootcamp2026!`):

| Email | Кто | Роль |
|---|---|---|
| `jabrail@campus.ru` | Джабраил Темурзиев | Администратор (+ доступ в админку Django) |
| `tamerlan@campus.ru` | Тамерлан Баркинхоев | Диспетчер |
| `bers@campus.ru` | Берс Барахоев | Исполнитель |
| `yasmina@campus.ru` | Ясмина Бекова | Руководитель |
| `hadi@campus.ru` | Хади Хамхоева | Сотрудник (заявитель) |
| `guest@campus.ru` | Гость Кампуса | Не подтверждён — вход отдаёт 403 `USER_NOT_APPROVED` |

Роль заявителя есть у всех: любой сотрудник может подать заявку.

## Структура проекта

```
config/                 настройки Django, корневой urls, WSGI/ASGI
apps/
  common/               базовая модель, единый обработчик ошибок API
  users/                User + Role, JWT-вход, RBAC-пермишены, управление ролями
    permissions.py      проверки по ролям
    management/commands/seed_demo.py
  tickets/
    models.py           Ticket, Comment, StatusHistory, Category, Location
                        + ALLOWED_TRANSITIONS — единственный источник правды
    services.py         вся бизнес-логика переходов, никакой логики во вьюхах
    permissions.py      контекстные права на объект
    views.py            ViewSet: CRUD + действия
tests/                  сценарии из чек-листа ТЗ
docs/                   openapi.yaml и описание API
```

**Правило проекта:** статус заявки меняется только через `apps/tickets/services.py`.
Вьюха разбирает HTTP, сервис применяет бизнес-правило, модель хранит данные.

## Жизненный цикл заявки

```
                   ┌──────────── отказ исполнителя ────────────┐
                   ▼                                           │
  создана → [new] → [assigned] → [in_progress] → [done] → [closed]
              │          │             │            │
              │          │             │            └─ переоткрытие (1 раз) → [reopened]
              └──────────┴─────────────┴─────────────────────────→ [cancelled]
```

`reopened` возвращается в `assigned` / `in_progress`. `closed` и `cancelled` — терминальные.

Правила, зашитые в сервисы:

- назначить исполнителя может только диспетчер (и только пользователя с ролью «Исполнитель»);
- исполнитель работает только с назначенной **ему** заявкой;
- отказ от заявки требует причины и возвращает заявку в пул (`new`, исполнитель снят);
- завершение требует описания результата;
- закрытие делает заявитель, оценка 1–5 обязательна;
- переоткрыть заявку может только автор, только из `done` и только один раз;
- `DELETE /tickets/{id}/` не стирает строку, а переводит заявку в `cancelled` (аудит).

## Аутентификация и RBAC

Два слоя, оба на Backend:

1. **Роль** — `permission_classes` (`IsAdmin`, `IsDispatcherOrAdmin`, …).
2. **Контекст** — `get_queryset()` фильтрует выдачу, `has_object_permission` и
   сервисы проверяют, что пользователь связан именно с этой заявкой.

Поэтому чужая заявка отдаёт `404` (её нет в области видимости), а запрещённое
действие над своей — `403`. Кнопок во фронте недостаточно, весь запрет живёт в API.

## Формат ошибок

```json
{"error": {"code": "conflict", "message": "Переход «Новая» → «Выполнена» не разрешён."}}
```

| Код | Когда |
|---|---|
| 400 | невалидные данные, отсутствует обязательная причина/оценка |
| 401 | нет или протух токен |
| 403 | роль или контекст не позволяют действие |
| 404 | ресурса нет или он вне области видимости пользователя |
| 409 | действие противоречит жизненному циклу (недопустимый переход, второе переоткрытие) |

## Возможности сверх обязательного MVP

- **SLA** — срок считается по матрице «категория × приоритет», есть флаг и фильтр
  просрочки, при переоткрытии срок пересчитывается
- **Номера заявок** вида `2026-00001` и поиск по номеру
- **Вложения** — фото «до» и «после» с проверкой типа, размера и количества
- **Связи заявок** — дубликат, связанная, блокирующая
- **Уведомления** — на все переходы, со счётчиком непрочитанных и настройками каналов
- **Отчёты** — сводка по службе, нагрузка по исполнителям, выгрузка в CSV

## Уведомления на почту

Каждое событие заявки пишется в таблицу уведомлений и, если пользователь не
отключил письма, уходит ему на email. Три правила, на которых это держится:

- письмо отправляется **после коммита транзакции** (`transaction.on_commit`) —
  нельзя написать «заявка назначена», если транзакция потом откатилась;
- сбой SMTP логируется, но не роняет запрос: заявка уже создана, письмо вторично;
- тихий режим и отключение писем — в `GET/PATCH /api/v1/notifications/preferences/`,
  интервал тишины корректно работает и через полночь (22:00–08:00).

В разработке письма печатаются в консоль, реальная отправка включается через SMTP:

```bash
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.yandex.ru
EMAIL_PORT=587
EMAIL_HOST_USER=...
EMAIL_HOST_PASSWORD=...
```

## Безопасность

- **Прод не запустится с настройками разработчика**: при `DJANGO_DEBUG=0`
  приложение падает на старте, если не задан `DJANGO_SECRET_KEY`, если
  `DJANGO_ALLOWED_HOSTS` пуст или содержит `*`, либо если при включённом
  Keycloak не передан `OIDC_RP_CLIENT_SECRET`.
- **HTTPS-режим**: HSTS, редирект на https, `Secure`-куки, `SECURE_PROXY_SSL_HEADER`
  для работы за обратным прокси — включаются автоматически при `DEBUG=0`.
- **Заголовки**: `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`,
  `Cross-Origin-Opener-Policy: same-origin`.
- **Файлы проверяются по содержимому**, а не по заголовку `Content-Type`:
  переименованный в `.png` исполняемый файл отклоняется по сигнатуре.
- **Перебор паролей** ограничен: 10 попыток входа и 5 регистраций в минуту.
- **Права проверяются на сервере** на каждый запрос, роль и статус читаются из БД,
  поэтому блокировка и отзыв роли действуют мгновенно.
- Размер тела запроса и количество полей формы ограничены.

`python manage.py check --deploy` в прод-режиме проходит без замечаний по безопасности.

## Качество кода

```bash
ruff check .          # линтер: pyflakes, isort, bugbear, bandit, Django-правила
ruff format .         # единый формат
pytest                # 117 тестов
coverage run -m pytest && coverage report   # покрытие 91%
```

Перед коммитом линтер и форматтер запускаются автоматически, хуки ставятся
один раз: `pre-commit install`.

## Тесты

```bash
pytest
```

117 тестов: весь чек-лист ТЗ (вход, доступ без авторизации, CRUD заявки, назначение,
комментарии, статусы, переоткрытие, управление ролями, запрещённые действия,
невалидные данные, несуществующий ресурс), авторизация с Keycloak и без него,
а также SLA, вложения, связи, уведомления, письма и отчёты.
Покрытие — 91%.

## Работа с ветками

- `main` — технический каркас. Прямые коммиты в него не делаем, только через merge request.
- Личные ветки участников: `<имя>-dev` (например `jabrail-dev`).
- Ветка задачи: `feature/<короткое-описание>`, merge request в `main` после зелёного `pytest`.

Перед пушем:

```bash
pytest && git push origin <ваша-ветка>
```
