"""Run the detection engine on stored transactions and keep alerts in step with the results."""
import pandas as pd
from django.conf import settings
from django.db import transaction as dbtx
from django.utils import timezone

from ..models import AlertEvent, DetectionSettings, FraudAlert, Transaction
from . import detection

SEVERITY_FOR = {"suspicious": "medium", "high_risk": "high"}


def config_for(owner):
    row = DetectionSettings.objects.filter(owner=owner).first()
    return detection.merged_config(row.values if row else {})


def _frame(qs):
    rows = list(qs.values("id", "account_id", "currency", "amount", "timestamp", "counterparty", "location", "duplicates_in_file"))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["amount"] = df["amount"].astype(float)
    df.index = pd.Index(df["id"].to_numpy())  # label rows by transaction id (unnamed, so "id" is not ambiguous)
    return df


def _alert_text(tx, level, reasons):
    kind = "High-risk" if level == "high_risk" else "Suspicious"
    return f"{kind}: {tx.get_tx_type_display().lower()} of {tx.currency} {tx.amount:,.2f} on account {tx.account_id}"


def analyse_owner(owner, account_ids=None, actor=None):
    """(Re)analyse an owner's transactions. If account_ids is given, only those accounts are re-scored,
    because every rule compares a transaction with the same account's history. Returns a summary dict."""
    qs = Transaction.objects.filter(owner=owner)
    if account_ids is not None:
        qs = qs.filter(account_id__in=list(account_ids))
    df = _frame(qs)
    if df.empty:
        return {"analysed": 0, "flagged": 0, "alerts_created": 0, "alerts_cleared": 0}
    result = detection.analyse(df, config_for(owner), tz=settings.TIME_ZONE)
    now = timezone.now()
    txs = {t.pk: t for t in qs}
    for pk, t in txs.items():
        r = result.loc[pk]
        t.risk_score, t.risk_level, t.baseline = int(r["score"]), r["level"], r["baseline"]
        t.explanations, t.analysed_at = r["reasons"], now
    created = cleared = flagged = 0
    with dbtx.atomic():
        Transaction.objects.bulk_update(txs.values(), ["risk_score", "risk_level", "baseline", "explanations", "analysed_at"], batch_size=500)
        existing = {a.transaction_id: a for a in FraudAlert.objects.filter(transaction_id__in=txs.keys())}
        for pk, t in txs.items():
            alert = existing.get(pk)
            if t.risk_level in SEVERITY_FOR:
                flagged += 1
                fields = dict(severity=SEVERITY_FOR[t.risk_level], title=_alert_text(t, t.risk_level, t.explanations)[:200], reasons=t.explanations,
                              recommended_action=detection.recommended_action(t.risk_level))
                if alert is None:
                    alert = FraudAlert.objects.create(owner=owner, transaction=t, **fields)
                    AlertEvent.objects.create(alert=alert, actor=None, kind="created", message="Alert created automatically by the detection rules.")
                    created += 1
                elif alert.status != "resolved" or alert.resolution == "auto_cleared":
                    for k, v in fields.items():
                        setattr(alert, k, v)
                    if alert.status == "resolved":  # previously auto-cleared, now flagged again
                        alert.status, alert.resolution, alert.resolved_at = "open", "", None
                        AlertEvent.objects.create(alert=alert, kind="reopened", message="Re-analysis flagged this transaction again.")
                    alert.save()
                else:  # an analyst already resolved it: keep their decision, refresh the evidence only
                    alert.reasons = t.explanations
                    alert.save(update_fields=["reasons", "updated_at"])
            elif alert is not None and alert.status != "resolved":
                alert.status, alert.resolution, alert.resolved_at = "resolved", "auto_cleared", now
                alert.save()
                AlertEvent.objects.create(alert=alert, kind="resolved", message="Cleared automatically: re-analysis no longer flags this transaction.")
                cleared += 1
    return {"analysed": len(txs), "flagged": flagged, "alerts_created": created, "alerts_cleared": cleared}
