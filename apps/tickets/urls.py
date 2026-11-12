from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .reports import ExecutorReportView, SummaryReportView, TicketExportView
from .views import (
    AttachmentDownloadView,
    CategoryViewSet,
    LocationViewSet,
    TicketViewSet,
)

router = DefaultRouter()
router.register("tickets", TicketViewSet, basename="ticket")
router.register("categories", CategoryViewSet, basename="category")
router.register("locations", LocationViewSet, basename="location")

urlpatterns = [
    path(
        "attachments/<int:pk>/download/",
        AttachmentDownloadView.as_view(),
        name="attachment-download",
    ),
    path("reports/summary/", SummaryReportView.as_view(), name="report-summary"),
    path("reports/executors/", ExecutorReportView.as_view(), name="report-executors"),
    path("reports/export/", TicketExportView.as_view(), name="report-export"),
    path("", include(router.urls)),
]
