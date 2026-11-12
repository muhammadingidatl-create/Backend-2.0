from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.common.errors import ConsentRequired, UserBlocked, UserNotApproved

from .models import (
    ConsentAcceptance,
    ConsentVersion,
    Role,
    RoleCode,
    User,
    UserStatus,
)


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ("id", "code", "name", "description")


class UserSerializer(serializers.ModelSerializer):
    roles = RoleSerializer(many=True, read_only=True)
    role_codes = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "uid",
            "email",
            "username",
            "full_name",
            "phone",
            "telegram_chat_id",
            "status",
            "roles",
            "role_codes",
            "is_active",
        )
        read_only_fields = (
            "id",
            "uid",
            "email",
            "username",
            "telegram_chat_id",
            "roles",
            "role_codes",
            "status",
            "is_active",
        )

    def get_role_codes(self, obj) -> list[str]:
        return sorted(role.code for role in obj.roles.all())


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """Правка собственного профиля.

    Email и username менять нельзя: по email пользователь связывается с учётной
    записью в Keycloak, и подмена адреса позволила бы занять чужой аккаунт
    до его первого входа.
    """

    class Meta:
        model = User
        fields = ("full_name", "phone")


class UserPublicSerializer(serializers.ModelSerializer):
    """Урезанное представление пользователя.

    Исполнителю для работы достаточно имени и роли: почта, телефон и
    Telegram — персональные данные, доступ к ним есть только у диспетчера
    и администратора.
    """

    role_codes = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "full_name", "role_codes")
        read_only_fields = fields

    def get_role_codes(self, obj) -> list[str]:
        return sorted(role.code for role in obj.roles.all())


class ConsentVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentVersion
        fields = ("id", "version", "body", "effective_at")


class RegisterSerializer(serializers.ModelSerializer):
    """Регистрация: роль `guest`, статус `pending_approval`, согласие обязательно."""

    password = serializers.CharField(write_only=True, validators=[validate_password])
    consent_accepted = serializers.BooleanField(write_only=True)

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "username",
            "full_name",
            "phone",
            "password",
            "consent_accepted",
        )
        extra_kwargs = {
            # username не обязателен: выводим его из email, если не прислали.
            "username": {"required": False},
        }

    def validate_consent_accepted(self, value):
        if not value:
            raise ConsentRequired()
        return value

    @transaction.atomic
    def create(self, validated_data):
        validated_data.pop("consent_accepted")
        password = validated_data.pop("password")
        validated_data.setdefault("username", validated_data["email"].split("@")[0][:150])

        user = User(**validated_data, status=UserStatus.PENDING_APPROVAL)
        user.set_password(password)
        user.save()

        guest = Role.objects.filter(code=RoleCode.GUEST).first()
        if guest:
            user.roles.add(guest)

        current = ConsentVersion.current()
        if current is None:
            raise ConsentRequired(
                "В системе нет активной версии согласия — обратитесь к администратору."
            )
        ConsentAcceptance.objects.create(user=user, consent_version=current)
        return user


class LoginSerializer(TokenObtainPairSerializer):
    """Вход по email + паролю. В токен кладём роли и статус."""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["email"] = user.email
        token["uid"] = str(user.uid)
        token["status"] = user.status
        token["roles"] = sorted(role.code for role in user.roles.all())
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user
        if user.status == UserStatus.BLOCKED:
            raise UserBlocked()
        if user.status != UserStatus.ACTIVE:
            raise UserNotApproved()
        data["user"] = UserSerializer(user).data
        return data


class LogoutSerializer(serializers.Serializer):
    """Выход. refresh нужен только для токенного режима, при сессии не обязателен."""

    refresh = serializers.CharField(required=False, allow_blank=True)


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, validators=[validate_password])

    def validate_old_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Текущий пароль указан неверно.")
        return value


class ApproveUserSerializer(serializers.Serializer):
    """Подтверждение учётной записи администратором с выдачей роли."""

    role = serializers.SlugRelatedField(
        slug_field="code", queryset=Role.objects.all(), required=False
    )


class RoleAssignSerializer(serializers.Serializer):
    role = serializers.SlugRelatedField(slug_field="code", queryset=Role.objects.all())


class ConsentAcceptSerializer(serializers.Serializer):
    """Принятие актуальной версии согласия уже зарегистрированным пользователем."""

    accepted = serializers.BooleanField()

    def validate_accepted(self, value):
        if not value:
            raise ConsentRequired()
        return value
