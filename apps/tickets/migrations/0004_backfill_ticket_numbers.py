"""Проставляем номера уже существующим заявкам.

Поле number уникально, поэтому пустые строки в существующих строках привели бы
к нарушению уникальности при первом же сохранении.
"""
from django.db import migrations


def backfill(apps, schema_editor):
    Ticket = apps.get_model("tickets", "Ticket")
    counters = {}
    for ticket in Ticket.objects.filter(number="").order_by("created_at", "id"):
        year = ticket.created_at.year
        counters[year] = counters.get(year, 0) + 1
        ticket.number = f"{year}-{counters[year]:05d}"
        ticket.save(update_fields=["number"])


class Migration(migrations.Migration):

    dependencies = [("tickets", "0003_ticket_number_attachment_ticketlink")]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
