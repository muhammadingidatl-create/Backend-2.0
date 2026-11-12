"""Заполняем uid у существующих пользователей и делаем поле уникальным."""
import uuid

from django.db import migrations, models


def fill_uids(apps, schema_editor):
    User = apps.get_model("users", "User")
    for user in User.objects.filter(uid__isnull=True).iterator():
        user.uid = uuid.uuid4()
        user.save(update_fields=["uid"])


class Migration(migrations.Migration):

    dependencies = [
        ("users", "0002_consentversion_user_approved_at_user_approved_by_and_more"),
    ]

    operations = [
        migrations.RunPython(fill_uids, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="user",
            name="uid",
            field=models.UUIDField(
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name="публичный id",
            ),
        ),
    ]
