from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("apps.users.urls")),
    path("api/v1/", include("apps.tickets.urls")),
    path("api/v1/", include("apps.notifications.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path(
        "api/redoc/",
        SpectacularRedocView.as_view(url_name="schema"),
        name="redoc",
    ),
]

# MEDIA намеренно не раздаётся напрямую: вложения приватны и отдаются
# только через /api/v1/attachments/<id>/download/ с проверкой прав.

if settings.KEYCLOAK_ENABLED:
    # /oidc/authenticate/ — уводит в Keycloak, /oidc/callback/ — принимает code
    # и заводит сессию Django. /oidc/logout/ — выход с завершением SSO-сессии.
    urlpatterns += [path("oidc/", include("mozilla_django_oidc.urls"))]
