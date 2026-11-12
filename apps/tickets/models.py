from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

from apps.common.models import TimeStampedModel


class TicketStatus(models.TextChoices):
    """Жизненный цикл заявки."""

    NEW = "new", "Новая"
    ASSIGNED = "assigned", "Назначена"
    IN_PROGRESS = "in_progress", "В работе"
    DONE = "done", "Выполнена"
    REOPENED = "reopened", "Переоткрыта"
    CLOSED = "closed", "Закрыта"
    CANCELLED = "cancelled", "Отменена"


#: Разрешённые переходы. Единственный источник правды для машины состояний.
ALLOWED_TRANSITIONS = {
    TicketStatus.NEW: {TicketStatus.ASSIGNED, TicketStatus.CANCELLED},
    TicketStatus.ASSIGNED: {
        TicketStatus.IN_PROGRESS,
        TicketStatus.NEW,  # отказ исполнителя возвращает заявку в пул
        TicketStatus.CANCELLED,
    },
    TicketStatus.IN_PROGRESS: {
        TicketStatus.DONE,
        TicketStatus.NEW,  # отказ исполнителя
        TicketStatus.CANCELLED,
    },
    TicketStatus.DONE: {TicketStatus.CLOSED, TicketStatus.REOPENED},
    TicketStatus.REOPENED: {
        TicketStatus.ASSIGNED,
        TicketStatus.IN_PROGRESS,
        TicketStatus.CANCELLED,
    },
    TicketStatus.CLOSED: set(),
    TicketStatus.CANCELLED: set(),
}

#: Статусы, в которых заявка считается завершённой.
TERMINAL_STATUSES = {TicketStatus.CLOSED, TicketStatus.CANCELLED}

#: Максимальное число переоткрытий одной заявки (ТЗ: «один раз»).
MAX_REOPEN_COUNT = 1


#: Множитель срока по приоритету: критичная заявка должна быть сделана быстрее,
#: чем плановая, даже если категория одна и та же.
SLA_PRIORITY_FACTOR = {
    "critical": 0.25,
    "high": 0.5,
    "normal": 1.0,
    "low": 2.0,
}


class Priority(models.TextChoices):
    LOW = "low", "Низкий"
    NORMAL = "normal", "Обычный"
    HIGH = "high", "Высокий"
    CRITICAL = "critical", "Критический"


class Building(models.TextChoices):
    A = "A", "Корпус А"
    B = "B", "Корпус Б"


class Category(models.Model):
    """Справочник категорий работ: сантехника, электрика, мебель, клининг..."""

    name = models.CharField("название", max_length=100, unique=True)
    slug = models.SlugField("код", max_length=100, unique=True)
    default_sla_hours = models.PositiveIntegerField("SLA, часов", default=24)
    is_active = models.BooleanField("активна", default=True)

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        ordering = ("name",)

    def __str__(self):
        return self.name


class Location(models.Model):
    """Помещение кампуса: корпус, этаж, зона."""

    class Zone(models.TextChoices):
        CLUSTER = "cluster", "Учебный кластер"
        GAME = "game", "Игровая"
        KITCHEN = "kitchen", "Кухня"
        MEETING = "meeting", "Переговорная"
        WC = "wc", "Санузел"
        TECH = "tech", "Техническое помещение"

    building = models.CharField("корпус", max_length=1, choices=Building.choices)
    floor = models.PositiveSmallIntegerField("этаж")
    zone = models.CharField("зона", max_length=16, choices=Zone.choices)
    name = models.CharField("название/номер", max_length=100)

    class Meta:
        verbose_name = "помещение"
        verbose_name_plural = "помещения"
        ordering = ("building", "floor", "name")
        unique_together = ("building", "floor", "name")

    def __str__(self):
        return f"{self.building}-{self.floor} {self.name}"


class TicketNumberSequence(models.Model):
    """Счётчик номеров заявок по годам.

    Раньше номер вычислялся как «максимум по таблице плюс один». При двух
    одновременных запросах оба читали одно и то же значение и получали
    одинаковый номер — падала уникальность. Счётчик в отдельной строке
    берётся с блокировкой, поэтому выдача номеров строго последовательна.
    """

    year = models.PositiveIntegerField("год", primary_key=True)
    last_number = models.PositiveIntegerField("последний номер", default=0)

    class Meta:
        verbose_name = "счётчик номеров заявок"
        verbose_name_plural = "счётчики номеров заявок"

    def __str__(self):
        return f"{self.year}: {self.last_number}"

    @classmethod
    def next_number(cls):
        year = timezone.now().year
        with transaction.atomic():
            cls.objects.get_or_create(year=year)
            # SELECT ... FOR UPDATE: параллельная транзакция подождёт здесь,
            # а не получит тот же номер.
            counter = cls.objects.select_for_update().get(year=year)
            counter.last_number += 1
            counter.save(update_fields=["last_number"])
            return f"{year}-{counter.last_number:05d}"


class TicketQuerySet(models.QuerySet):
    """Правило видимости заявок — единственный источник правды.

    Используется и списком заявок, и выдачей вложений: если правило разъедется
    по разным местам, где-нибудь обязательно откроется чужая заявка.
    """

    def visible_to(self, user):
        if user.is_admin or user.is_dispatcher or user.is_manager:
            return self
        if user.is_executor:
            return self.filter(Q(assignee=user) | Q(applicant=user))
        return self.filter(applicant=user)


class Ticket(TimeStampedModel):
    """Заявка на хозяйственные или технические работы."""

    number = models.CharField(
        "номер",
        max_length=20,
        unique=True,
        blank=True,
        db_index=True,
        help_text="Человекочитаемый номер вида 2026-00001, по нему ищут заявку.",
    )
    title = models.CharField("тема", max_length=200)
    description = models.TextField("описание")
    status = models.CharField(
        "статус",
        max_length=16,
        choices=TicketStatus.choices,
        default=TicketStatus.NEW,
        db_index=True,
    )
    priority = models.CharField(
        "приоритет", max_length=16, choices=Priority.choices, default=Priority.NORMAL
    )
    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name="tickets",
        verbose_name="категория",
        null=True,
        blank=True,
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.PROTECT,
        related_name="tickets",
        verbose_name="помещение",
        null=True,
        blank=True,
    )
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tickets",
        verbose_name="заявитель",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_tickets",
        verbose_name="исполнитель",
    )

    reopen_count = models.PositiveSmallIntegerField("переоткрытий", default=0)
    rating = models.PositiveSmallIntegerField(
        "оценка",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    resolution = models.TextField("результат работ", blank=True)
    cancel_reason = models.TextField("причина отмены", blank=True)

    objects = TicketQuerySet.as_manager()

    due_at = models.DateTimeField("срок по SLA", null=True, blank=True)
    assigned_at = models.DateTimeField("назначена", null=True, blank=True)
    completed_at = models.DateTimeField("выполнена", null=True, blank=True)
    closed_at = models.DateTimeField("закрыта", null=True, blank=True)

    class Meta:
        verbose_name = "заявка"
        verbose_name_plural = "заявки"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["status", "assignee"])]

    def __str__(self):
        return f"{self.number or self.pk} {self.title}"

    def save(self, *args, **kwargs):
        if not self.number:
            self.number = TicketNumberSequence.next_number()
        super().save(*args, **kwargs)

    @property
    def is_overdue(self):
        """Просрочена: срок вышел, а заявка ещё не закрыта."""
        return bool(self.due_at and not self.is_terminal and timezone.now() > self.due_at)

    @property
    def time_to_due(self):
        if not self.due_at or self.is_terminal:
            return None
        return self.due_at - timezone.now()

    @property
    def is_terminal(self):
        return self.status in TERMINAL_STATUSES

    @property
    def can_be_reopened(self):
        return self.status == TicketStatus.DONE and self.reopen_count < MAX_REOPEN_COUNT

    def can_transition_to(self, new_status):
        return new_status in ALLOWED_TRANSITIONS.get(self.status, set())


class Comment(TimeStampedModel):
    """Комментарий к заявке."""

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="comments",
        verbose_name="заявка",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="comments",
        verbose_name="автор",
    )
    text = models.TextField("текст")
    is_internal = models.BooleanField(
        "служебный",
        default=False,
        help_text="Виден только сотрудникам службы, заявитель его не получает.",
    )

    class Meta:
        verbose_name = "комментарий"
        verbose_name_plural = "комментарии"
        ordering = ("created_at",)

    def __str__(self):
        return f"Комментарий к #{self.ticket_id}"


class StatusHistory(models.Model):
    """Журнал изменений статуса — прозрачность обработки заявки."""

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="history",
        verbose_name="заявка",
    )
    from_status = models.CharField(
        "из статуса", max_length=16, choices=TicketStatus.choices, blank=True
    )
    to_status = models.CharField("в статус", max_length=16, choices=TicketStatus.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="status_changes",
        verbose_name="кто изменил",
    )
    comment = models.TextField("комментарий", blank=True)
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        verbose_name = "запись истории"
        verbose_name_plural = "история статусов"
        ordering = ("created_at",)

    def __str__(self):
        return f"#{self.ticket_id}: {self.from_status} → {self.to_status}"


def attachment_upload_path(instance, filename):
    return f"tickets/{instance.ticket_id}/{instance.kind}/{filename}"


class Attachment(TimeStampedModel):
    """Фото и файлы к заявке.

    Разделение на `before`/`after` не косметика: приёмка работ строится на том,
    что исполнитель приложил фото результата.
    """

    class Kind(models.TextChoices):
        BEFORE = "before", "До работ"
        AFTER = "after", "После работ"
        EXTRA = "extra", "Дополнительно"

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="attachments",
        verbose_name="заявка",
    )
    file = models.FileField("файл", upload_to=attachment_upload_path)
    kind = models.CharField("тип", max_length=10, choices=Kind.choices, default=Kind.EXTRA)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="attachments",
        verbose_name="кто загрузил",
    )
    original_name = models.CharField("исходное имя", max_length=255, blank=True)
    size = models.PositiveIntegerField("размер, байт", default=0)
    content_type = models.CharField("MIME-тип", max_length=100, blank=True)

    class Meta:
        verbose_name = "вложение"
        verbose_name_plural = "вложения"
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.get_kind_display()} к {self.ticket_id}"


class TicketLink(models.Model):
    """Связь между заявками: дубликат, связанная, блокирующая."""

    class Kind(models.TextChoices):
        DUPLICATE = "duplicate", "Дубликат"
        RELATED = "related", "Связанная"
        BLOCKED_BY = "blocked_by", "Заблокирована заявкой"

    source = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="links_from",
        verbose_name="заявка",
    )
    target = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="links_to",
        verbose_name="связанная заявка",
    )
    kind = models.CharField("тип связи", max_length=16, choices=Kind.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ticket_links",
        verbose_name="кто связал",
    )
    created_at = models.DateTimeField("когда", auto_now_add=True)

    class Meta:
        verbose_name = "связь заявок"
        verbose_name_plural = "связи заявок"
        unique_together = ("source", "target", "kind")

    def __str__(self):
        return f"{self.source_id} —{self.kind}→ {self.target_id}"


# Псевдонимы наборов значений для OpenAPI: генератор схемы не умеет
# резолвить вложенные классы вроде Attachment.Kind по строке пути.
ATTACHMENT_KIND_CHOICES = Attachment.Kind.choices
TICKET_LINK_KIND_CHOICES = TicketLink.Kind.choices
LOCATION_ZONE_CHOICES = Location.Zone.choices
