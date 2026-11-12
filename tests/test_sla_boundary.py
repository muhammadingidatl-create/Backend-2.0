"""Граничные тесты SLA."""

import pytest
from django.utils import timezone

from apps.tickets.models import Ticket


pytestmark = pytest.mark.django_db


def test_ticket_before_due_at_is_not_overdue(applicant, category, location):
    """Пока срок не вышел, заявка не просрочена."""
    ticket = Ticket.objects.create(
        title="В пределах SLA",
        description="Срок ещё не наступил",
        applicant=applicant,
        category=category,
        location=location,
        due_at=timezone.now() + timezone.timedelta(minutes=5),
    )
    assert ticket.is_overdue is False


def test_ticket_one_second_after_due_at_is_overdue(applicant, category, location):
    """Через секунду после due_at — уже просрочена."""
    ticket = Ticket.objects.create(
        title="Просрочка SLA",
        description="Проверяем секунду после due_at",
        applicant=applicant,
        category=category,
        location=location,
        due_at=timezone.now() - timezone.timedelta(seconds=1),
    )
    assert ticket.is_overdue is True
