from django.urls import path

from . import views

urlpatterns = [
    path("", views.scan_url, name="scan"),
    path("check/", views.check_hub, name="check_hub"),
    path("history/", views.scan_history, name="scan_history"),
    path("messages/", views.scan_message, name="message_scan"),
    path("messages/<int:analysis_id>/", views.message_detail, name="message_detail"),
    path("documents/", views.scan_document, name="document_scan"),
    path("documents/<int:analysis_id>/", views.document_detail, name="document_detail"),
    path("incidents/", views.incident_list, name="incidents"),
    path("incidents/new/", views.incident_create, name="incident_create"),
    path("incidents/<int:incident_id>/", views.incident_detail, name="incident_detail"),
    path("incidents/<int:incident_id>/edit/", views.incident_update, name="incident_update"),
    path("incidents/<int:incident_id>/note/", views.incident_note, name="incident_note"),
    path("incidents/<int:incident_id>/delete/", views.incident_delete, name="incident_delete"),
    path("reports/", views.reports_index, name="reports"),
    path("reports/export/<str:kind>/", views.export_csv, name="export_csv"),
    path("reports/<str:kind>/<int:analysis_id>/", views.report_download, name="report_download"),
    path("<int:scan_id>/", views.scan_detail, name="scan_detail"),
]
