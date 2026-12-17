from django.urls import path

from . import api

urlpatterns = [
    path("transactions/", api.TransactionList.as_view(), name="api-transactions"),
    path("transactions/export/", api.TransactionExport.as_view(), name="api-transactions-export"),
    path("transactions/analytics/", api.Analytics.as_view(), name="api-transactions-analytics"),
    path("transactions/report.pdf", api.ReportPDF.as_view(), name="api-transactions-report"),
    path("transactions/detection-settings/", api.DetectionConfig.as_view(), name="api-detection-settings"),
    path("transactions/imports/", api.ImportList.as_view(), name="api-imports"),
    path("transactions/imports/<int:pk>/", api.ImportDetail.as_view(), name="api-import-detail"),
    path("transactions/imports/<int:pk>/validate/", api.ImportValidate.as_view(), name="api-import-validate"),
    path("transactions/imports/<int:pk>/confirm/", api.ImportConfirm.as_view(), name="api-import-confirm"),
    path("transactions/imports/<int:pk>/cancel/", api.ImportCancel.as_view(), name="api-import-cancel"),
    path("transactions/<int:pk>/", api.TransactionDetail.as_view(), name="api-transaction-detail"),
    path("transactions/<int:pk>/reanalyse/", api.TransactionReanalyse.as_view(), name="api-transaction-reanalyse"),
    path("fraud-alerts/", api.AlertList.as_view(), name="api-alerts"),
    path("fraud-alerts/<int:pk>/", api.AlertDetail.as_view(), name="api-alert-detail"),
]
