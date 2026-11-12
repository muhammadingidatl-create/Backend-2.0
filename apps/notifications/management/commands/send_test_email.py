"""Проверка почтовой конфигурации: отправляет тестовое письмо.

    python manage.py send_test_email you@example.com

Показывает, каким бэкендом и через какой сервер ушло письмо, чтобы не гадать,
почему «письма не приходят»: не настроен SMTP, не тот порт или не тот пароль.
"""

from django.conf import settings
from django.core.mail import get_connection, send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Отправляет тестовое письмо и печатает параметры подключения."

    def add_arguments(self, parser):
        parser.add_argument("email", help="адрес получателя")
        parser.add_argument(
            "--subject",
            default="Проверка почты Help-desk АХО",
            help="тема письма",
        )

    def handle(self, *args, **options):
        recipient = options["email"]
        backend = settings.EMAIL_BACKEND.rsplit(".", 2)[-2]

        self.stdout.write("Параметры отправки:")
        self.stdout.write(f"  backend: {settings.EMAIL_BACKEND}")
        if "smtp" in settings.EMAIL_BACKEND:
            self.stdout.write(f"  host:    {settings.EMAIL_HOST}:{settings.EMAIL_PORT}")
            self.stdout.write(f"  tls:     {settings.EMAIL_USE_TLS}")
            self.stdout.write(f"  user:    {settings.EMAIL_HOST_USER or '(не задан)'}")
            if not settings.EMAIL_HOST_USER or not settings.EMAIL_HOST_PASSWORD:
                # Внутренние почтовые релеи часто принимают письма без авторизации,
                # поэтому не запрещаем отправку, а предупреждаем.
                self.stdout.write(
                    self.style.WARNING(
                        "  учётные данные не заданы — сработает только на сервере, "
                        "не требующем авторизации"
                    )
                )
        self.stdout.write(f"  from:    {settings.DEFAULT_FROM_EMAIL}")
        self.stdout.write(f"  to:      {recipient}")

        body = (
            "Это тестовое письмо системы Help-desk АХО кампуса.\n\n"
            "Если вы его видите — почтовые уведомления настроены верно:\n"
            "новые заявки, назначения, выполнение и переоткрытие будут приходить сюда.\n\n"
            f"Адрес системы: {settings.SITE_URL}/app/\n"
            "--\nОтключить письма можно в настройках уведомлений."
        )

        try:
            connection = get_connection(fail_silently=False)
            sent = send_mail(
                subject=f"{settings.EMAIL_SUBJECT_PREFIX}{options['subject']}",
                message=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                connection=connection,
                fail_silently=False,
            )
        except Exception as error:  # noqa: BLE001 — показать причину человеку
            raise CommandError(f"Отправка не удалась: {error}") from error

        if sent:
            self.stdout.write(self.style.SUCCESS(f"Отправлено писем: {sent} ({backend})"))
        else:
            self.stdout.write(self.style.WARNING("Письмо не отправлено."))
