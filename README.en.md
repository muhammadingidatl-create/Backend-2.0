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
