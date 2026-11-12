import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class RoleCode(models.TextChoices):
    """Роли системы.

    Набор взят из ролевой матрицы легаси-бота и сведён с ролями из ТЗ:
    guest/employee/peer/tenant/security — это «Заявитель», остальные — служба АХО.
    """

    GUEST = "guest", "Гость"
    EMPLOYEE = "employee", "Сотрудник"
    PEER = "peer", "Учащийся"
    TENANT = "tenant", "Арендатор"
    SECURITY = "security", "Служба безопасности"
    EXECUTOR = "executor", "Исполнитель"
    DISPATCHER = "dispatcher", "Диспетчер"
    MANAGER = "manager", "Руководитель"
    ADMIN = "admin", "Администратор"


#: Роли, которые подают заявки (в терминах ТЗ — «Заявитель»).
REQUESTER_ROLES = frozenset(
    {
        RoleCode.GUEST,
        RoleCode.EMPLOYEE,
        RoleCode.PEER,
        RoleCode.TENANT,
        RoleCode.SECURITY,
    }
)

#: Роли службы АХО: видят чужие заявки.
STAFF_ROLES = frozenset({RoleCode.EXECUTOR, RoleCode.DISPATCHER, RoleCode.MANAGER, RoleCode.ADMIN})


class UserStatus(models.TextChoices):
    PENDING_APPROVAL = "pending_approval", "Ожидает подтверждения"
    ACTIVE = "active", "Активен"
    BLOCKED = "blocked", "Заблокирован"
    DELETED = "deleted", "Удалён (анонимизирован)"


class Role(models.Model):
    """Справочник ролей. Отдельная таблица, чтобы админ мог выдавать/отзывать роли."""

    code = models.CharField("код", max_length=32, unique=True, choices=RoleCode.choices)
    name = models.CharField("название", max_length=64)
    description = models.TextField("описание", blank=True)

    class Meta:
        verbose_name = "роль"
        verbose_name_plural = "роли"
        ordering = ("code",)

    def __str__(self):
        return self.name


class User(AbstractUser):
    """Пользователь кампуса. У одного пользователя может быть несколько ролей."""

    uid = models.UUIDField("публичный id", default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField("email", unique=True)
    full_name = models.CharField("ФИО", max_length=150, blank=True)
    phone = models.CharField("телефон", max_length=32, blank=True)
    telegram_chat_id = models.BigIntegerField(
        "telegram chat id",
        null=True,
        blank=True,
        unique=True,
        help_text="Для миграции пользователей со старого Telegram-бота.",
    )
    status = models.CharField(
        "статус",
        max_length=20,
        choices=UserStatus.choices,
        default=UserStatus.PENDING_APPROVAL,
        db_index=True,
    )
    roles = models.ManyToManyField(Role, related_name="users", blank=True, verbose_name="роли")
    approved_at = models.DateTimeField("подтверждён", null=True, blank=True)
    approved_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_users",
        verbose_name="кем подтверждён",
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return self.full_name or self.email

    # --- помощники для RBAC ---

    @property
    def role_codes(self):
        return set(self.roles.values_list("code", flat=True))

    def has_role(self, *codes):
        if self.is_superuser:
            return True
        return bool(self.role_codes & set(codes))

    @property
    def is_approved(self):
        return self.status == UserStatus.ACTIVE

    @property
    def is_applicant(self):
        return self.has_role(*REQUESTER_ROLES)

    @property
    def is_executor(self):
        return self.has_role(RoleCode.EXECUTOR)

    @property
    def is_dispatcher(self):
        return self.has_role(RoleCode.DISPATCHER)

    @property
    def is_manager(self):
        return self.has_role(RoleCode.MANAGER)

    @property
    def is_admin(self):
        return self.is_superuser or self.has_role(RoleCode.ADMIN)

    @property
    def is_staff_role(self):
        return self.has_role(*STAFF_ROLES)

    def approve(self, *, by, role=None):
        """Подтвердить учётную запись и при необходимости выдать роль."""
        self.status = UserStatus.ACTIVE
        self.approved_at = timezone.now()
        self.approved_by = by
        self.save(update_fields=["status", "approved_at", "approved_by"])
        if role is not None:
            self.roles.add(role)
        return self

    def anonymize(self):
        """GDPR: обезличиваем профиль, не удаляя связанные заявки."""
        self.email = f"deleted-{self.uid}@anonymized.invalid"
        self.username = f"deleted-{self.uid.hex[:12]}"
        self.full_name = "Удалённый пользователь"
        self.phone = ""
        self.telegram_chat_id = None
        self.status = UserStatus.DELETED
        self.is_active = False
        self.set_unusable_password()
        self.save()
        self.roles.clear()
        return self


class ConsentVersion(models.Model):
    """Версия текста согласия на обработку персональных данных."""

    version = models.CharField("версия", max_length=20, unique=True)
    body = models.TextField("текст согласия")
    effective_at = models.DateTimeField("действует с", default=timezone.now)
    is_active = models.BooleanField("активна", default=True)

    class Meta:
        verbose_name = "версия согласия"
        verbose_name_plural = "версии согласия"
        ordering = ("-effective_at",)

    def __str__(self):
        return f"Согласие v{self.version}"

    @classmethod
    def current(cls):
        return (
            cls.objects.filter(is_active=True, effective_at__lte=timezone.now())
            .order_by("-effective_at")
            .first()
        )


class ConsentAcceptance(models.Model):
    """Факт принятия пользователем конкретной версии согласия."""

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="consents",
        verbose_name="пользователь",
    )
    consent_version = models.ForeignKey(
        ConsentVersion,
        on_delete=models.PROTECT,
        related_name="acceptances",
        verbose_name="версия согласия",
    )
    accepted_at = models.DateTimeField("принято", auto_now_add=True)

    class Meta:
        verbose_name = "принятое согласие"
        verbose_name_plural = "принятые согласия"
        unique_together = ("user", "consent_version")
        ordering = ("-accepted_at",)

    def __str__(self):
        return f"{self.user} → v{self.consent_version.version}"
