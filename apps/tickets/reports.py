"""Отчёты для руководителя и диспетчера.

Считаем агрегатами в БД, а не в Python: на реальных объёмах выгружать все
заявки в память ради среднего времени — плохая идея.
"""

import csv

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.users.models import RoleCode
from apps.users.permissions import HasAnyRole

from .models import TERMINAL_STATUSES, Ticket, TicketStatus


class CanViewReports(HasAnyRole):
    """Отчёты видят руководитель, диспетчер и администратор."""

    required_roles = (RoleCode.MANAGER, RoleCode.DISPATCHER, RoleCode.ADMIN)
    message = "Отчёты доступны руководителю и диспетчеру."


def _resolution_time():
    return ExpressionWrapper(F("closed_at") - F("created_at"), output_field=DurationField())


def build_summary():
    """Сводка по службе: статусы, просрочка, средние время и оценка."""
    now = timezone.now()
    tickets = Ticket.objects.all()

    by_status = {
        row["status"]: row["count"] for row in tickets.values("status").annotate(count=Count("id"))
    }
    closed = tickets.filter(status=TicketStatus.CLOSED, closed_at__isnull=False)
    avg_resolution = closed.annotate(t=_resolution_time()).aggregate(v=Avg("t"))["v"]

    overdue = tickets.filter(due_at__lt=now).exclude(status__in=TERMINAL_STATUSES)

    return {
        "total": tickets.count(),
        "by_status": {code: by_status.get(code, 0) for code, _ in TicketStatus.choices},
        "by_priority": {
            row["priority"]: row["count"]
            for row in tickets.values("priority").annotate(count=Count("id"))
        },
        "open": tickets.exclude(status__in=TERMINAL_STATUSES).count(),
        "overdue": overdue.count(),
        "reopened": tickets.filter(reopen_count__gt=0).count(),
        "avg_resolution_hours": (
            round(avg_resolution.total_seconds() / 3600, 2) if avg_resolution else None
        ),
        "avg_rating": tickets.aggregate(v=Avg("rating"))["v"],
    }


def build_executor_report():
    """Нагрузка и качество работы по исполнителям."""
    from django.contrib.auth import get_user_model

    User = get_user_model()
    now = timezone.now()

    rows = (
        User.objects.filter(roles__code=RoleCode.EXECUTOR)
        .distinct()
        .annotate(
            assigned=Count("assigned_tickets", distinct=True),
            in_progress=Count(
                "assigned_tickets",
                filter=Q(assigned_tickets__status=TicketStatus.IN_PROGRESS),
                distinct=True,
            ),
            closed=Count(
                "assigned_tickets",
                filter=Q(assigned_tickets__status=TicketStatus.CLOSED),
                distinct=True,
            ),
            overdue=Count(
                "assigned_tickets",
                filter=Q(assigned_tickets__due_at__lt=now)
                & ~Q(assigned_tickets__status__in=TERMINAL_STATUSES),
                distinct=True,
            ),
            avg_rating=Avg("assigned_tickets__rating"),
        )
        .values(
            "id",
            "email",
            "full_name",
            "assigned",
            "in_progress",
            "closed",
            "overdue",
            "avg_rating",
        )
    )
    return list(rows)


@extend_schema(tags=["reports"], responses={200: None})
class SummaryReportView(APIView):
    """Сводный отчёт по заявкам."""

    permission_classes = (CanViewReports,)

    def get(self, request):
        return Response(build_summary())


@extend_schema(tags=["reports"], responses={200: None})
class ExecutorReportView(APIView):
    """Отчёт по исполнителям: сколько назначено, закрыто, просрочено."""

    permission_classes = (CanViewReports,)

    def get(self, request):
        return Response(build_executor_report())


@extend_schema(tags=["reports"], responses={(200, "text/csv"): None})
class TicketExportView(APIView):
    """Выгрузка заявок в CSV — то, что руководитель откроет в Excel."""

    permission_classes = (CanViewReports,)

    def get(self, request):
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="tickets-{timezone.now():%Y-%m-%d}.csv"'
        )
        response.write("﻿")  # BOM, иначе Excel ломает кириллицу

        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "Номер",
                "Тема",
                "Статус",
                "Приоритет",
                "Категория",
                "Помещение",
                "Заявитель",
                "Исполнитель",
                "Создана",
                "Срок",
                "Закрыта",
                "Просрочена",
                "Переоткрытий",
                "Оценка",
            ]
        )

        tickets = Ticket.objects.select_related(
            "category", "location", "applicant", "assignee"
        ).order_by("number")
        for ticket in tickets:
            writer.writerow(
                [
                    ticket.number,
                    ticket.title,
                    ticket.get_status_display(),
                    ticket.get_priority_display(),
                    ticket.category.name if ticket.category else "",
                    str(ticket.location) if ticket.location else "",
                    ticket.applicant.email,
                    ticket.assignee.email if ticket.assignee else "",
                    ticket.created_at.strftime("%Y-%m-%d %H:%M"),
                    ticket.due_at.strftime("%Y-%m-%d %H:%M") if ticket.due_at else "",
                    ticket.closed_at.strftime("%Y-%m-%d %H:%M") if ticket.closed_at else "",
                    "да" if ticket.is_overdue else "нет",
                    ticket.reopen_count,
                    ticket.rating or "",
                ]
            )
        return response
