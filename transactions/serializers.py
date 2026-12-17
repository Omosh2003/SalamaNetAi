from rest_framework import serializers

from .models import AlertEvent, FraudAlert, ImportBatch, Transaction
from .services import detection


class TransactionSerializer(serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.username", read_only=True)
    risk_label = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()
    recommended_action = serializers.SerializerMethodField()
    alert_id = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = ["id", "reference", "account_id", "amount", "currency", "tx_type", "timestamp", "status", "counterparty", "location", "channel", "source",
                  "risk_score", "risk_level", "risk_label", "explanations", "baseline", "summary", "recommended_action", "analysed_at", "alert_id",
                  "duplicates_in_file", "batch", "owner_name", "created_at", "updated_at"]
        read_only_fields = ["id", "source", "risk_score", "risk_level", "explanations", "baseline", "analysed_at", "duplicates_in_file", "batch", "created_at", "updated_at"]

    def get_risk_label(self, o):
        return {"normal": "Normal", "suspicious": "Suspicious", "high_risk": "High risk"}.get(o.risk_level, "Not analysed yet")

    def get_summary(self, o):
        return detection.plain_summary(o.risk_level, o.risk_score or 0, o.explanations, o.baseline) if o.analysed_at else "This transaction has not been analysed yet."

    def get_recommended_action(self, o):
        return detection.recommended_action(o.risk_level) if o.analysed_at else ""

    def get_alert_id(self, o):
        return getattr(getattr(o, "alert", None), "pk", None) if hasattr(o, "alert") else None

    def to_internal_value(self, data):
        # Accept "kes" as well as "KES": normalise before the validators run.
        if hasattr(data, "copy") and isinstance(data.get("currency"), str):
            data = data.copy()
            data["currency"] = data["currency"].strip().upper()
        return super().to_internal_value(data)

    def validate(self, attrs):
        request = self.context["request"]
        ref = attrs.get("reference", getattr(self.instance, "reference", None))
        qs = Transaction.objects.filter(owner=request.user, reference__iexact=ref)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({"reference": "You already have a transaction with this reference."})
        return attrs


class AlertEventSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()

    class Meta:
        model = AlertEvent
        fields = ["kind", "message", "actor", "created_at"]

    def get_actor(self, o):
        return o.actor.get_username() if o.actor else "System"


class FraudAlertSerializer(serializers.ModelSerializer):
    transaction = TransactionSerializer(read_only=True)
    events = AlertEventSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    severity_label = serializers.CharField(source="get_severity_display", read_only=True)
    resolution_label = serializers.CharField(source="get_resolution_display", read_only=True)

    class Meta:
        model = FraudAlert
        fields = ["id", "title", "severity", "severity_label", "status", "status_label", "resolution", "resolution_label", "reasons", "recommended_action",
                  "transaction", "events", "created_at", "updated_at", "resolved_at"]


class FraudAlertListSerializer(FraudAlertSerializer):
    transaction = serializers.SerializerMethodField()

    def get_transaction(self, o):
        t = o.transaction
        return {"id": t.pk, "reference": t.reference, "account_id": t.account_id, "amount": str(t.amount), "currency": t.currency, "timestamp": t.timestamp,
                "risk_score": t.risk_score, "risk_level": t.risk_level}

    class Meta(FraudAlertSerializer.Meta):
        fields = [f for f in FraudAlertSerializer.Meta.fields if f != "events"]


class AlertActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["acknowledge", "resolve", "reopen", "note"])
    resolution = serializers.ChoiceField(choices=["confirmed_fraud", "not_fraud", "inconclusive"], required=False)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)

    def validate(self, a):
        if a["action"] == "resolve" and not a.get("resolution"):
            raise serializers.ValidationError({"resolution": "Say how this alert was resolved: confirmed fraud, genuine transaction, or could not be determined."})
        if a["action"] == "note" and not a.get("note", "").strip():
            raise serializers.ValidationError({"note": "Write a note first."})
        return a


class ImportBatchSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ImportBatch
        fields = ["id", "filename", "file_format", "status", "status_label", "total_rows", "valid_rows", "imported_rows", "rejected_rows", "duplicate_rows",
                  "flagged_rows", "column_mapping", "defaults", "problems", "created_at", "completed_at"]
        read_only_fields = fields
