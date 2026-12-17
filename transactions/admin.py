from django.contrib import admin

from .models import AlertEvent, DetectionSettings, FraudAlert, ImportBatch, Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ("reference", "owner", "account_id", "amount", "currency", "timestamp", "risk_level", "risk_score")
    list_filter = ("risk_level", "status", "channel", "currency")
    search_fields = ("reference", "account_id", "counterparty")
    readonly_fields = ("risk_score", "risk_level", "explanations", "baseline", "analysed_at")


@admin.register(FraudAlert)
class FraudAlertAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "severity", "status", "resolution", "created_at")
    list_filter = ("severity", "status", "resolution")


admin.site.register([AlertEvent, ImportBatch, DetectionSettings])
