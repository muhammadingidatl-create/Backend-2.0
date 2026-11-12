from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import logout as django_logout
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import CreateAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.common.errors import ConsentRequired

from .models import ConsentAcceptance, ConsentVersion, Role, User, UserStatus
from .permissions import IsAdmin, IsApprovedUser, IsStaffRole
from .serializers import (
    ApproveUserSerializer,
    ChangePasswordSerializer,
    ConsentAcceptSerializer,
    ConsentVersionSerializer,
    LoginSerializer,
    LogoutSerializer,
    ProfileUpdateSerializer,
    RegisterSerializer,
    RoleAssignSerializer,
    RoleSerializer,
    UserPublicSerializer,
    UserSerializer,
)


@extend_schema(tags=["auth"])
class RegisterView(CreateAPIView):
    """Регистрация. Публичный endpoint, учётка создаётся в статусе ожидания."""

    serializer_class = RegisterSerializer
    permission_classes = (AllowAny,)
    queryset = User.objects.all()
    throttle_scope = "register"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {
                "user": UserSerializer(user).data,
                "detail": "Учётная запись создана и ожидает подтверждения администратором.",
            },
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["auth"])
class LoginView(TokenObtainPairView):
    """Вход по email и паролю. Возвращает пару токенов и профиль."""

    serializer_class = LoginSerializer
    permission_classes = (AllowAny,)
    throttle_scope = "login"


def keycloak_logout_url(request):
    """URL завершения сессии в Keycloak (RP-initiated logout).

    Одного `django_logout` мало: без выхода в Keycloak его SSO-сессия жива, и
    следующий вход пройдёт молча, без формы — пользователь решит, что не вышел.
    """
    params = {"post_logout_redirect_uri": request.build_absolute_uri(settings.LOGOUT_REDIRECT_URL)}
    id_token = request.session.get("oidc_id_token")
    if id_token:
        params["id_token_hint"] = id_token
    else:
        params["client_id"] = settings.OIDC_RP_CLIENT_ID
    return f"{settings.OIDC_OP_LOGOUT_ENDPOINT}?{urlencode(params)}"


@extend_schema(tags=["auth"], request=LogoutSerializer, responses={205: None})
class LogoutView(APIView):
    """Выход: гасим сессию Django и отзываем refresh-токен, если он передан."""

    permission_classes = (IsApprovedUser,)

    def post(self, request):
        serializer = LogoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=False)
        refresh = serializer.validated_data.get("refresh") if serializer.validated_data else None

        body = {}
        if refresh:
            try:
                RefreshToken(refresh).blacklist()
            except TokenError:
                body["detail"] = "Refresh-токен уже недействителен."

        if request.session.session_key:
            if settings.KEYCLOAK_ENABLED:
                # фронт должен увести браузер по этому адресу, чтобы закрыть SSO-сессию
                body["keycloak_logout_url"] = keycloak_logout_url(request)
            django_logout(request)

        return Response(body or None, status=status.HTTP_205_RESET_CONTENT)


@extend_schema(
    tags=["auth"],
    responses={200: None},
    description="Выдаёт CSRF-куку и токен. Нужен браузерному клиенту перед "
    "первым небезопасным запросом при работе по сессии.",
)
class CSRFTokenView(APIView):
    """CSRF-токен для клиентов, работающих по сессионной куке."""

    permission_classes = (AllowAny,)
    authentication_classes = ()

    @method_decorator(ensure_csrf_cookie)
    def get(self, request):
        return Response({"csrftoken": get_token(request)})


@extend_schema(tags=["auth"])
class MeView(APIView):
    """Текущий пользователь, его роли и статус."""

    permission_classes = (IsApprovedUser,)

    @extend_schema(responses=UserSerializer)
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    @extend_schema(request=ProfileUpdateSerializer, responses=UserSerializer)
    def patch(self, request):
        serializer = ProfileUpdateSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user).data)


@extend_schema(tags=["auth"], request=ChangePasswordSerializer, responses={204: None})
class ChangePasswordView(APIView):
    permission_classes = (IsApprovedUser,)

    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["consent"])
class ConsentCurrentView(APIView):
    """Актуальная версия согласия на обработку персональных данных."""

    permission_classes = (AllowAny,)

    @extend_schema(responses=ConsentVersionSerializer)
    def get(self, request):
        current = ConsentVersion.current()
        if current is None:
            raise ConsentRequired("Активная версия согласия не настроена.")
        return Response(ConsentVersionSerializer(current).data)


@extend_schema(tags=["consent"], request=ConsentAcceptSerializer)
class ConsentAcceptView(APIView):
    """Принять актуальную версию согласия (например, после её обновления)."""

    permission_classes = (IsApprovedUser,)
    serializer_class = ConsentAcceptSerializer

    def post(self, request):
        serializer = ConsentAcceptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        current = ConsentVersion.current()
        if current is None:
            raise ConsentRequired("Активная версия согласия не настроена.")
        ConsentAcceptance.objects.get_or_create(user=request.user, consent_version=current)
        return Response(
            {"detail": f"Согласие версии {current.version} принято."},
            status=status.HTTP_200_OK,
        )


@extend_schema(tags=["roles"])
class RoleViewSet(viewsets.ReadOnlyModelViewSet):
    """Справочник ролей."""

    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = (IsApprovedUser,)


@extend_schema_view(list=extend_schema(tags=["users"]), retrieve=extend_schema(tags=["users"]))
class UserViewSet(viewsets.ReadOnlyModelViewSet):
    """Пользователи. Читают сотрудники службы, администрирование — только админ."""

    queryset = User.objects.prefetch_related("roles").all()
    serializer_class = UserSerializer
    permission_classes = (IsStaffRole,)
    filterset_fields = ("roles__code", "status", "is_active")
    search_fields = ("email", "full_name")

    def get_serializer_class(self):
        """Полные данные видят только диспетчер и администратор.

        Исполнителю и руководителю отдаём имя и роль без контактов.
        """
        user = self.request.user
        if user.is_authenticated and (user.is_admin or user.is_dispatcher):
            return UserSerializer
        return UserPublicSerializer

    @extend_schema(request=ApproveUserSerializer, responses=UserSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAdmin])
    def approve(self, request, pk=None):
        """Подтвердить учётную запись и выдать рабочую роль."""
        user = self.get_object()
        serializer = ApproveUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.approve(by=request.user, role=serializer.validated_data.get("role"))
        return Response(UserSerializer(user).data)

    @extend_schema(request=None, responses=UserSerializer)
    @action(detail=True, methods=["post"], permission_classes=[IsAdmin])
    def block(self, request, pk=None):
        """Заблокировать учётную запись."""
        user = self.get_object()
        # is_active не трогаем: иначе JWT-аутентификация отдаст невнятный 401
        # вместо 403 USER_BLOCKED. Единственный источник правды — status.
        user.status = UserStatus.BLOCKED
        user.save(update_fields=["status"])
        return Response(UserSerializer(user).data)

    @extend_schema(request=RoleAssignSerializer, responses=UserSerializer)
    @action(detail=True, methods=["post"], url_path="roles", permission_classes=[IsAdmin])
    def grant_role(self, request, pk=None):
        """Выдать роль пользователю (только администратор)."""
        user = self.get_object()
        serializer = RoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user.roles.add(serializer.validated_data["role"])
        return Response(UserSerializer(user).data)

    @extend_schema(responses=UserSerializer)
    @action(
        detail=True,
        methods=["delete"],
        url_path=r"roles/(?P<role_code>[^/.]+)",
        permission_classes=[IsAdmin],
    )
    def revoke_role(self, request, pk=None, role_code=None):
        """Отозвать роль у пользователя (только администратор)."""
        user = self.get_object()
        role = get_object_or_404(Role, code=role_code)
        user.roles.remove(role)
        return Response(UserSerializer(user).data)

    @extend_schema(responses=UserSerializer)
    @action(
        detail=True,
        methods=["delete"],
        url_path="gdpr-delete",
        permission_classes=[IsAdmin],
    )
    def gdpr_delete(self, request, pk=None):
        """GDPR: обезличить профиль, сохранив связанные заявки."""
        user = self.get_object()
        user.anonymize()
        return Response(UserSerializer(user).data)
