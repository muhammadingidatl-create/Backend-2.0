"""Настройки проекта Help-desk АХО."""

import os
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DJANGO_DEBUG", "1") == "1"

DEV_SECRET_KEY = "dev-insecure-secret-key"
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY", DEV_SECRET_KEY)
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("DJANGO_ALLOWED_HOSTS", "*" if DEBUG else "").split(",")
    if host.strip()
]

# Ошибиться конфигурацией прода должно быть невозможно: падаем на старте,
# а не отдаём наружу сервис с ключом из репозитория.
if not DEBUG:
    if SECRET_KEY == DEV_SECRET_KEY:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY не задан. С отключённым DEBUG использовать "
            "ключ по умолчанию нельзя."
        )
    if not ALLOWED_HOSTS or "*" in ALLOWED_HOSTS:
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS должен содержать конкретные домены.")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third-party
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    # local
    "apps.users",
    "apps.tickets",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

if os.getenv("DB_ENGINE") == "postgres":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME", "helpdesk"),
            "USER": os.getenv("DB_USER", "helpdesk"),
            "PASSWORD": os.getenv("DB_PASSWORD", "helpdesk"),
            "HOST": os.getenv("DB_HOST", "localhost"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_USER_MODEL = "users.User"

# --- Аутентификация -------------------------------------------------------
# local     — свой вход по email+паролю с выдачей JWT (работает без Keycloak)
# keycloak  — вход через Keycloak (OIDC) с сессией Django, схема BFF
# both      — оба способа одновременно
AUTH_MODE = os.getenv("AUTH_MODE", "local")
KEYCLOAK_ENABLED = AUTH_MODE in {"keycloak", "both"}
LOCAL_AUTH_ENABLED = AUTH_MODE in {"local", "both"}

# Адрес, который видит браузер (по нему же приходит iss в токене),
# и адрес, по которому до Keycloak достучится сам бэкенд из контейнера.
KEYCLOAK_URL = os.getenv("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
KEYCLOAK_INTERNAL_URL = os.getenv("KEYCLOAK_INTERNAL_URL", KEYCLOAK_URL).rstrip("/")
KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "helpdesk")

_realm_public = f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect"
_realm_internal = f"{KEYCLOAK_INTERNAL_URL}/realms/{KEYCLOAK_REALM}/protocol/openid-connect"

AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]

if KEYCLOAK_ENABLED:
    INSTALLED_APPS.append("mozilla_django_oidc")
    AUTHENTICATION_BACKENDS.insert(0, "apps.users.oidc.HelpdeskOIDCBackend")

# Параметры OIDC вычисляем всегда: так их видно в тестах и при отладке,
# а включает интеграцию только AUTH_MODE.
if True:
    OIDC_RP_CLIENT_ID = os.getenv("OIDC_RP_CLIENT_ID", "helpdesk-backend")
    OIDC_RP_CLIENT_SECRET = os.getenv(
        "OIDC_RP_CLIENT_SECRET", "helpdesk-backend-secret" if DEBUG else ""
    )
    # Требуем секрет только если Keycloak реально включён.
    if KEYCLOAK_ENABLED and not DEBUG and not OIDC_RP_CLIENT_SECRET:
        raise ImproperlyConfigured(
            "OIDC_RP_CLIENT_SECRET обязателен при AUTH_MODE=keycloak в проде."
        )
    OIDC_RP_SIGN_ALGO = "RS256"
    OIDC_RP_SCOPES = "openid email profile"

    # Пользователя ведём на публичный адрес, сервер-серверные вызовы — на внутренний.
    OIDC_OP_AUTHORIZATION_ENDPOINT = f"{_realm_public}/auth"
    OIDC_OP_TOKEN_ENDPOINT = f"{_realm_internal}/token"
    OIDC_OP_USER_ENDPOINT = f"{_realm_internal}/userinfo"
    OIDC_OP_JWKS_ENDPOINT = f"{_realm_internal}/certs"
    OIDC_OP_LOGOUT_ENDPOINT = f"{_realm_public}/logout"

    OIDC_STORE_ID_TOKEN = True  # нужен как id_token_hint при выходе из Keycloak
    OIDC_STORE_ACCESS_TOKEN = False
    OIDC_CREATE_USER = True
    OIDC_AUTHENTICATE_CLASS = "mozilla_django_oidc.views.OIDCAuthenticationRequestView"
    OIDC_OP_LOGOUT_URL_METHOD = "apps.users.views.keycloak_logout_url"

LOGIN_URL = "/api/v1/auth/login/" if not KEYCLOAK_ENABLED else "/oidc/authenticate/"
LOGIN_REDIRECT_URL = os.getenv("LOGIN_REDIRECT_URL", "/api/v1/auth/me/")
LOGOUT_REDIRECT_URL = os.getenv("LOGOUT_REDIRECT_URL", "/api/docs/")

# Сессионная кука: HttpOnly обязателен — токены и сессия не должны быть видны JS.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
CSRF_TRUSTED_ORIGINS = [
    origin for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",") if origin
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

# --- Безопасность ---------------------------------------------------------
# В проде всё общение только по HTTPS, куки не отдаются по HTTP и не видны JS.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False  # фронт читает токен и шлёт его заголовком

if not DEBUG:
    SECURE_SSL_REDIRECT = os.getenv("SECURE_SSL_REDIRECT", "1") == "1"
    SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "31536000"))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # За обратным прокси Django должен понимать, что снаружи был HTTPS.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

# Ограничение размера тела запроса: защита от заливки гигабайтов в память.
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv("DATA_UPLOAD_MAX_MEMORY_SIZE", 5 * 1024 * 1024))
FILE_UPLOAD_MAX_MEMORY_SIZE = DATA_UPLOAD_MAX_MEMORY_SIZE
DATA_UPLOAD_MAX_NUMBER_FIELDS = 200

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "Europe/Moscow"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Ограничения вложений (см. apps/tickets/services.py)
MAX_ATTACHMENT_SIZE = int(os.getenv("MAX_ATTACHMENT_SIZE", 20 * 1024 * 1024))
MAX_ATTACHMENTS_PER_KIND = int(os.getenv("MAX_ATTACHMENTS_PER_KIND", "5"))
ALLOWED_ATTACHMENT_TYPES = (
    "image/jpeg",
    "image/png",
    "image/heic",
    "image/webp",
    "application/pdf",
)
# Требовать фото результата перед завершением заявки
REQUIRE_AFTER_PHOTO = os.getenv("REQUIRE_AFTER_PHOTO", "0") == "1"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    # Сессия — для браузера (Keycloak + BFF), JWT — для машинных клиентов
    # (адаптер Telegram-бота, будущая мобилка).
    # Порядок важен: DRF берёт заголовок WWW-Authenticate у ПЕРВОГО класса.
    # У сессии его нет, поэтому запрос без авторизации получал бы 403 вместо 401.
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("apps.users.permissions.IsApprovedUser",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
        "rest_framework.filters.SearchFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.common.exceptions.api_exception_handler",
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=int(os.getenv("JWT_ACCESS_MINUTES", "60"))),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=int(os.getenv("JWT_REFRESH_DAYS", "7"))),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
}

# Ограничение частоты запросов: защита от перебора паролей.
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = ("rest_framework.throttling.ScopedRateThrottle",)
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "login": os.getenv("THROTTLE_LOGIN", "10/min"),
    "register": os.getenv("THROTTLE_REGISTER", "5/min"),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{asctime} {levelname} {name} {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "verbose"},
    },
    "root": {"handlers": ["console"], "level": os.getenv("LOG_LEVEL", "INFO")},
    "loggers": {
        "django.request": {"level": "WARNING", "propagate": True},
        "apps": {"level": os.getenv("APP_LOG_LEVEL", "INFO"), "propagate": True},
    },
}

# --- Почта ---------------------------------------------------------------
# В разработке письма печатаются в консоль, в проде — уходят по SMTP.
SITE_URL = os.getenv("SITE_URL", "http://localhost:8000").rstrip("/")
NOTIFY_EMAIL_ENABLED = os.getenv("NOTIFY_EMAIL_ENABLED", "1") == "1"
EMAIL_SUBJECT_PREFIX = "[Help-desk] "
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "helpdesk@campus.ru")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND",
    "django.core.mail.backends.console.EmailBackend"
    if DEBUG
    else "django.core.mail.backends.smtp.EmailBackend",
)
EMAIL_HOST = os.getenv("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "1") == "1"
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))

SPECTACULAR_SETTINGS = {
    "TITLE": "Help-desk АХО кампуса — API",
    "DESCRIPTION": "Внутренняя система управления заявками. Backend MVP.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
    # Без явных имён генератор придумывает Status8bcEnum и подобное —
    # такой контракт неприятно читать и невозможно стабильно версионировать.
    "ENUM_NAME_OVERRIDES": {
        "TicketStatusEnum": "apps.tickets.models.TicketStatus.choices",
        "TicketPriorityEnum": "apps.tickets.models.Priority.choices",
        "AttachmentKindEnum": "apps.tickets.models.ATTACHMENT_KIND_CHOICES",
        "TicketLinkKindEnum": "apps.tickets.models.TICKET_LINK_KIND_CHOICES",
        "LocationZoneEnum": "apps.tickets.models.LOCATION_ZONE_CHOICES",
        "BuildingEnum": "apps.tickets.models.Building.choices",
        "RoleCodeEnum": "apps.users.models.RoleCode.choices",
        "UserStatusEnum": "apps.users.models.UserStatus.choices",
        "NotificationTypeEnum": "apps.notifications.models.NotificationType.choices",
    },
}
