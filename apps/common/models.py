from django.db import models


class TimeStampedModel(models.Model):
    """Базовая модель с отметками времени."""

    created_at = models.DateTimeField("создано", auto_now_add=True)
    updated_at = models.DateTimeField("обновлено", auto_now=True)

    class Meta:
        abstract = True
