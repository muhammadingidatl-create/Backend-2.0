import django_filters as filters
from django.db.models import Q
from django.utils import timezone

from .models import TERMINAL_STATUSES, Ticket


class TicketFilter(filters.FilterSet):
    """Фильтры списка заявок, включая производные — просрочку и «мои»."""

    overdue = filters.BooleanFilter(method="filter_overdue", label="просроченные")
    mine = filters.BooleanFilter(method="filter_mine", label="мои заявки")
    created_after = filters.DateTimeFilter(field_name="created_at", lookup_expr="gte")
    created_before = filters.DateTimeFilter(field_name="created_at", lookup_expr="lte")

    class Meta:
        model = Ticket
        fields = ("status", "priority", "category", "location", "assignee", "number")

    def filter_overdue(self, queryset, name, value):
        expired = Q(due_at__lt=timezone.now()) & ~Q(status__in=TERMINAL_STATUSES)
        return queryset.filter(expired) if value else queryset.exclude(expired)

    def filter_mine(self, queryset, name, value):
        if not value:
            return queryset
        user = self.request.user
        return queryset.filter(Q(applicant=user) | Q(assignee=user))
