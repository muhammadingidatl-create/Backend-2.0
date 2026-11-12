"""Инициализируем счётчик номеров текущим максимумом.

Без этого на базе с уже созданными заявками счётчик начал бы с единицы
и первый же номер оказался бы занят.
"""

from django.db import migrations


def fill_sequence(apps, schema_editor):
    Ticket = apps.get_model("tickets", "Ticket")
    Sequence = apps.get_model("tickets", "TicketNumberSequence")

    last_by_year = {}
    for number in Ticket.objects.values_list("number", flat=True):
        if not number or "-" not in number:
            continue
        year, _, serial = number.partition("-")
        if year.isdigit() and serial.isdigit():
            last_by_year[int(year)] = max(last_by_year.get(int(year), 0), int(serial))

    for year, last in last_by_year.items():
        Sequence.objects.update_or_create(year=year, defaults={"last_number": last})


class Migration(migrations.Migration):
    dependencies = [("tickets", "0005_ticketnumbersequence")]

    operations = [migrations.RunPython(fill_sequence, migrations.RunPython.noop)]
