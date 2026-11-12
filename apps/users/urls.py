from django.conf import settings
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView, TokenVerifyView

from .views import (
    ChangePasswordView,
    ConsentAcceptView,
    ConsentCurrentView,
    CSRFTokenView,
    LoginView,
    LogoutView,
    MeView,
    RegisterView,
    RoleViewSet,
    UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("roles", RoleViewSet, basename="role")

urlpatterns = [
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/me/", MeView.as_view(), name="me"),
    path("auth/csrf/", CSRFTokenView.as_view(), name="csrf"),
    path("consent/current/", ConsentCurrentView.as_view(), name="consent-current"),
    path("consent/accept/", ConsentAcceptView.as_view(), name="consent-accept"),
    path("", include(router.urls)),
]

# Локальный вход по паролю: в режиме keycloak эти endpoint'ы не поднимаются,
# чтобы не было второго, неконтролируемого способа попасть в систему.
if settings.LOCAL_AUTH_ENABLED:
    urlpatterns = [
        path("auth/register/", RegisterView.as_view(), name="register"),
        path("auth/login/", LoginView.as_view(), name="login"),
        path("auth/refresh/", TokenRefreshView.as_view(), name="token-refresh"),
        path("auth/verify/", TokenVerifyView.as_view(), name="token-verify"),
        path("auth/password/", ChangePasswordView.as_view(), name="change-password"),
    ] + urlpatterns
