from django.urls import path

from . import views as v

urlpatterns = [
    path("", v.tx_list, name="tx_list"),
    path("new/", v.tx_create, name="tx_create"),
    path("export/", v.tx_export, name="tx_export"),
    path("analytics/", v.fraud_analytics, name="fraud_analytics"),
    path("analytics/report.pdf", v.fraud_report, name="fraud_report"),
    path("settings/", v.detection_settings, name="detection_settings"),
    path("import/", v.import_start, name="import_start"),
    path("import/history/", v.import_history, name="import_history"),
    path("import/<int:pk>/map/", v.import_map, name="import_map"),
    path("import/<int:pk>/review/", v.import_review, name="import_review"),
    path("import/<int:pk>/confirm/", v.import_confirm, name="import_confirm"),
    path("import/<int:pk>/cancel/", v.import_cancel, name="import_cancel"),
    path("import/<int:pk>/", v.import_detail, name="import_detail"),
    path("alerts/", v.alert_list, name="alert_list"),
    path("alerts/<int:pk>/", v.alert_detail, name="alert_detail"),
    path("alerts/<int:pk>/action/", v.alert_action, name="alert_action"),
    path("<int:pk>/", v.tx_detail, name="tx_detail"),
    path("<int:pk>/edit/", v.tx_edit, name="tx_edit"),
    path("<int:pk>/delete/", v.tx_delete, name="tx_delete"),
    path("<int:pk>/reanalyse/", v.tx_reanalyse, name="tx_reanalyse"),
]
