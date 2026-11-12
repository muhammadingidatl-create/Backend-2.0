"""Наполнение базы демо-данными для разработки и защиты проекта.

    python manage.py seed_demo

Пароль у всех демо-пользователей: Bootcamp2026!
"""

import os
import random
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from apps.tickets.models import Category, Location, Ticket, TicketStatus
from apps.users.models import (
    ConsentAcceptance,
    ConsentVersion,
    Role,
    RoleCode,
    User,
    UserStatus,
)

# Пароль демо-учёток. Только для локального стенда, в проде команда не запускается.
PASSWORD = os.getenv("SEED_DEMO_PASSWORD", "Bootcamp2026!")  # noqa: S105

CONSENT_TEXT = (
    "Я даю согласие на обработку моих персональных данных (ФИО, контактные данные, "
    "сведения о поданных заявках) администрации кампуса в целях обработки заявок "
    "административно-хозяйственной службы."
)

#: Команда проекта. Роли распределены по зонам ответственности на буткемпе.
DEMO_USERS = [
    ("jabrail@campus.ru", "Джабраил Темурзиев", RoleCode.ADMIN),
    ("tamerlan@campus.ru", "Тамерлан Баркинхоев", RoleCode.DISPATCHER),
    ("bers@campus.ru", "Берс Барахоев", RoleCode.EXECUTOR),
    ("yasmina@campus.ru", "Ясмина Бекова", RoleCode.MANAGER),
    ("hadi@campus.ru", "Хади Хамхоева", RoleCode.EMPLOYEE),
]

CATEGORIES = [
    ("Сантехника", "plumbing", 8),
    ("Электрика", "electricity", 4),
    ("Мебель", "furniture", 24),
    ("Клининг", "cleaning", 4),
    ("ИТ-оборудование", "it", 8),
    ("Кондиционирование", "hvac", 12),
    ("Замки и двери", "doors", 8),
]

LOCATIONS = [
    # Корпус А — учебная часть
    ("A", 1, Location.Zone.KITCHEN, "Кухня А-1"),
    ("A", 1, Location.Zone.WC, "Санузел А-1 левый"),
    ("A", 1, Location.Zone.TECH, "Щитовая А-1"),
    ("A", 2, Location.Zone.CLUSTER, "Кластер А-2.1"),
    ("A", 2, Location.Zone.CLUSTER, "Кластер А-2.2"),
    ("A", 2, Location.Zone.MEETING, "Переговорная А-2.3"),
    ("A", 2, Location.Zone.WC, "Санузел А-2"),
    ("A", 3, Location.Zone.CLUSTER, "Кластер А-3.1"),
    ("A", 3, Location.Zone.GAME, "Игровая А-3"),
    ("A", 3, Location.Zone.KITCHEN, "Кухня А-3"),
    ("A", 3, Location.Zone.WC, "Санузел А-3"),
    ("A", 4, Location.Zone.CLUSTER, "Кластер А-4.1"),
    ("A", 4, Location.Zone.MEETING, "Переговорная А-4.2"),
    # Корпус Б — общественная часть
    ("B", 1, Location.Zone.GAME, "Игровая Б-1"),
    ("B", 1, Location.Zone.KITCHEN, "Кухня Б-1"),
    ("B", 1, Location.Zone.WC, "Санузел Б-1"),
    ("B", 2, Location.Zone.MEETING, "Переговорная Б-2.1"),
    ("B", 2, Location.Zone.MEETING, "Переговорная Б-2.4"),
    ("B", 2, Location.Zone.CLUSTER, "Кластер Б-2.5"),
    ("B", 3, Location.Zone.GAME, "Зона отдыха Б-3"),
    ("B", 3, Location.Zone.KITCHEN, "Кухня Б-3"),
    ("B", 4, Location.Zone.TECH, "Серверная Б-4"),
    ("B", 4, Location.Zone.TECH, "Венткамера Б-4"),
]


# Заявка, помещение и категория подобраны по смыслу: кран течёт на кухне,
# а не в переговорной — на демонстрации это заметно.
DEMO_TICKETS = [
    (
        "Течёт кран на кухне",
        "Вода капает постоянно, под мойкой лужа.",
        "high",
        "plumbing",
        "Кухня А-1",
    ),
    (
        "Не включается свет в кластере",
        "Не горит половина ламп с самого утра.",
        "critical",
        "electricity",
        "Кластер А-2.1",
    ),
    (
        "Сломан стул в переговорной",
        "У стула отвалилась спинка, сидеть опасно.",
        "normal",
        "furniture",
        "Переговорная А-2.3",
    ),
    (
        "Не работает проектор",
        "Не видит ноутбук по HDMI, встреча сорвалась.",
        "high",
        "it",
        "Переговорная Б-2.4",
    ),
    (
        "Уборка после мероприятия",
        "Нужно убрать зал и вынести мусор.",
        "normal",
        "cleaning",
        "Игровая Б-1",
    ),
    (
        "Дует из кондиционера",
        "Холодный поток прямо на рабочие места.",
        "low",
        "hvac",
        "Кластер Б-2.5",
    ),
    (
        "Заедает замок двери",
        "Ключ проворачивается с трудом.",
        "normal",
        "doors",
        "Переговорная А-4.2",
    ),
    ("Забился слив в санузле", "Вода уходит очень медленно.", "high", "plumbing", "Санузел А-3"),
    ("Мигает лампа в коридоре", "Мерцает, режет глаза.", "low", "electricity", "Кластер А-3.1"),
    (
        "Нужна дополнительная розетка",
        "Не хватает питания для ноутбуков.",
        "normal",
        "electricity",
        "Кластер А-4.1",
    ),
    (
        "Не открывается окно",
        "Заклинило ручку, в помещении душно.",
        "normal",
        "doors",
        "Кластер Б-2.5",
    ),
    ("Сломался чайник", "Не нагревает воду.", "low", "it", "Кухня Б-3"),
    ("Скрипит дверь", "Мешает во время встреч.", "low", "doors", "Переговорная Б-2.1"),
    ("Закончились расходники", "Нужно пополнить санузел.", "normal", "cleaning", "Санузел Б-1"),
]


class Command(BaseCommand):
    help = "Создаёт роли, версию согласия, демо-пользователей и справочники."

    @transaction.atomic
    def handle(self, *args, **options):
        for code, label in RoleCode.choices:
            Role.objects.get_or_create(code=code, defaults={"name": label})
        self.stdout.write(self.style.SUCCESS(f"Роли: {Role.objects.count()}"))

        consent, _ = ConsentVersion.objects.get_or_create(
            version="1.0",
            defaults={"body": CONSENT_TEXT, "effective_at": timezone.now()},
        )

        for email, full_name, role_code in DEMO_USERS:
            user, created = User.objects.get_or_create(
                email=email,
                defaults={"username": email.split("@")[0], "full_name": full_name},
            )
            if created:
                user.set_password(PASSWORD)
            # Демо-пользователи сразу подтверждены, чтобы можно было войти.
            user.status = UserStatus.ACTIVE
            user.approved_at = timezone.now()
            user.save()
            user.roles.add(Role.objects.get(code=role_code))
            # Каждый сотрудник может подать заявку, поэтому роль заявителя — всем.
            user.roles.add(Role.objects.get(code=RoleCode.EMPLOYEE))
            # Джабраилу — доступ в админку Django.
            if role_code == RoleCode.ADMIN:
                user.is_staff = user.is_superuser = True
                user.save(update_fields=["is_staff", "is_superuser"])
            ConsentAcceptance.objects.get_or_create(user=user, consent_version=consent)

        # Пользователь, ожидающий подтверждения, — для демонстрации отказа входа.
        pending, created = User.objects.get_or_create(
            email="guest@campus.ru",
            defaults={"username": "guest", "full_name": "Гость Кампуса"},
        )
        if created:
            pending.set_password(PASSWORD)
            pending.save()
        pending.roles.add(Role.objects.get(code=RoleCode.GUEST))
        ConsentAcceptance.objects.get_or_create(user=pending, consent_version=consent)

        self.stdout.write(self.style.SUCCESS(f"Пользователи: {User.objects.count()}"))

        for name, slug, sla in CATEGORIES:
            Category.objects.get_or_create(
                slug=slug, defaults={"name": name, "default_sla_hours": sla}
            )
        for building, floor, zone, name in LOCATIONS:
            Location.objects.get_or_create(
                building=building, floor=floor, name=name, defaults={"zone": zone}
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Справочники: категорий {Category.objects.count()}, "
                f"помещений {Location.objects.count()}"
            )
        )
        self.seed_tickets()
        self.stdout.write(self.style.WARNING(f"Пароль всех демо-юзеров: {PASSWORD}"))
        self.stdout.write("guest@campus.ru — не подтверждён, вход отдаёт 403 USER_NOT_APPROVED")

    @override_settings(NOTIFY_EMAIL_ENABLED=False)
    def seed_tickets(self):
        """Заявки во всех статусах: без них отчёты и фильтры выглядят пустыми."""
        if Ticket.objects.exists():
            self.stdout.write("Заявки уже есть, пропускаю.")
            return

        from apps.tickets import services

        applicants = list(User.objects.filter(roles__code=RoleCode.EMPLOYEE).distinct())
        executor = User.objects.get(email="bers@campus.ru")
        dispatcher = User.objects.get(email="tamerlan@campus.ru")
        categories = {c.slug: c for c in Category.objects.all()}
        locations = {loc.name: loc for loc in Location.objects.all()}

        random.seed(21)  # одинаковые демо-данные при каждом запуске
        plan = (
            ["new"] * 3
            + ["assigned"] * 2
            + ["in_progress"] * 3
            + ["done"] * 2
            + ["closed"] * 3
            + ["cancelled"]
        )
        ratings = [5, 4, 3]

        for (title, description, priority, slug, place), target in zip(DEMO_TICKETS, plan):
            applicant = random.choice(applicants)
            ticket = Ticket.objects.create(
                title=title,
                description=description,
                priority=priority,
                category=categories.get(slug),
                location=locations.get(place),
                applicant=applicant,
            )
            # Завершённые заявки создаём давно — иначе среднее время закрытия
            # получится нулевым. Открытые — недавно, чтобы срок SLA ещё не вышел.
            if target in ("closed", "cancelled"):
                age = timedelta(days=random.randint(4, 18))
            else:
                age = timedelta(hours=random.randint(1, 6))
            Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now() - age)
            ticket.refresh_from_db()
            services.create_ticket(ticket, actor=applicant)

            if target == "new":
                continue
            services.assign(ticket, actor=dispatcher, assignee=executor)
            if target == "assigned":
                continue
            if target == "cancelled":
                services.cancel(ticket, actor=dispatcher, reason="Решили своими силами")
                continue
            services.start_work(ticket, actor=executor)
            if target == "in_progress":
                continue
            services.complete(
                ticket, actor=executor, resolution="Работы выполнены, проверено на месте."
            )
            if target == "done":
                continue
            services.confirm(ticket, actor=ticket.applicant, rating=ratings.pop())
            # Отметки времени тоже сдвигаем в прошлое, иначе среднее время
            # закрытия в отчёте будет равно возрасту заявки.
            created = timezone.now() - age
            Ticket.objects.filter(pk=ticket.pk).update(
                assigned_at=created + timedelta(hours=1),
                completed_at=created + timedelta(hours=random.randint(4, 12)),
                closed_at=created + timedelta(hours=random.randint(14, 26)),
            )

        # Две заявки делаем просроченными: иначе не видно ни фильтра, ни отчёта.
        overdue = Ticket.objects.filter(
            status__in=[TicketStatus.IN_PROGRESS, TicketStatus.ASSIGNED]
        ).order_by("number")[:2]
        Ticket.objects.filter(pk__in=[t.pk for t in overdue]).update(
            due_at=timezone.now() - timedelta(hours=5)
        )

        self.stdout.write(self.style.SUCCESS(f"Заявок создано: {Ticket.objects.count()}"))
