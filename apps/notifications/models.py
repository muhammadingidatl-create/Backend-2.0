from django.conf import settings
from django.db import models


class NotificationType(models.TextChoices):
    TICKET_CREATED = "ticket_created", "Заявка создана"
    TICKET_ASSIGNED = "ticket_assigned", "Вам назначена заявка"
    TICKET_STARTED = "ticket_started", "Работы начаты"
    TICKET_REJECTED = "ticket_rejected", "Исполнитель отказался"
    TICKET_COMPLETED = "ticket_completed", "Заявка выполнена"
    TICKET_REOPENED = "ticket_reopened", "Заявка переоткрыта"
    TICKET_CLOSED = "ticket_closed", "Заявка закрыта"
    TICKET_CANCELLED = "ticket_cancelled", "Заявка отменена"
    TICKET_COMMENTED = "ticket_commented", "Новый комментарий"
    SLA_BREACHED = "sla_breached", "Нарушен срок SLA"


class Notification(models.Model):
    """Уведомление внутри системы.

    Внешние каналы (email, Telegram) сюда не ходят: событие сначала фиксируется
    в БД, а доставка наружу — отдельная задача поверх этой таблицы.
    """

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
        verbose_name="получатель",
    )
    type = models.CharField("тип", max_length=32, choices=NotificationType.choices)
    title = models.CharField("заголовок", max_length=200)
    body = models.TextField("текст", blank=True)
    ticket = models.ForeignKey(
        "tickets.Ticket",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
        verbose_name="заявка",
    )
    is_read = models.BooleanField("прочитано", default=False, db_index=True)
    created_at = models.DateTimeField("создано", auto_now_add=True, db_index=True)
    read_at = models.DateTimeField("прочитано в", null=True, blank=True)

    class Meta:
        verbose_name = "уведомление"
        verbose_name_plural = "уведомления"
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"{self.get_type_display()} → {self.recipient_id}"


class NotificationPreference(models.Model):
    """Настройки доставки уведомлений.

    Уведомления в системе создаются всегда — это ещё и журнал событий заявки.
    Настройкой управляется только рассылка писем и часы тишины.
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preference",
        primary_key=True,
        verbose_name="пользователь",
    )
    email = models.BooleanField("на почту", default=True)
    quiet_mode = models.BooleanField("тихий режим", default=False)
    quiet_start = models.TimeField("тишина с", null=True, blank=True)
    quiet_end = models.TimeField("тишина до", null=True, blank=True)

    class Meta:
        verbose_name = "настройка уведомлений"
        verbose_name_plural = "настройки уведомлений"

    def __str__(self):
        return f"Настройки уведомлений {self.user_id}"
