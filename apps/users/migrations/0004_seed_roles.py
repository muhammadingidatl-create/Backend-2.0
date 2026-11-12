"""Справочник ролей — часть схемы, а не демо-данных.

Без ролей не работает даже регистрация (новичку выдаётся `guest`), поэтому
наполняем таблицу миграцией, а не командой seed_demo.
"""
from django.db import migrations

ROLES = [
    ("guest", "Гость"),
    ("employee", "Сотрудник"),
    ("peer", "Учащийся"),
    ("tenant", "Арендатор"),
    ("security", "Служба безопасности"),
    ("executor", "Исполнитель"),
    ("dispatcher", "Диспетчер"),
    ("manager", "Руководитель"),
    ("admin", "Администратор"),
]


def create_roles(apps, schema_editor):
    Role = apps.get_model("users", "Role")
    for code, name in ROLES:
        Role.objects.get_or_create(code=code, defaults={"name": name})


def drop_roles(apps, schema_editor):
    Role = apps.get_model("users", "Role")
    Role.objects.filter(code__in=[code for code, _ in ROLES]).delete()


class Migration(migrations.Migration):

    dependencies = [("users", "0003_user_uid_unique")]

    operations = [migrations.RunPython(create_roles, drop_roles)]
