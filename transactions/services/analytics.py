"""Financial fraud analytics from real stored data (Pandas + NumPy). Nothing here is invented:
with no transactions every number is zero and the page says so."""
import numpy as np
import pandas as pd
from django.conf import settings

from ..models import FraudAlert
from .detection import RULE_LABELS


def _frame(qs):
    rows = list(qs.values("id", "account_id", "amount", "currency", "timestamp", "risk_level", "risk_score", "baseline", "explanations", "analysed_at"))
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["amount"] = df["amount"].astype(float)
    df["local"] = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert(settings.TIME_ZONE)
    return df


def summary(qs, days=30):
    df = _frame(qs)
    total = len(df)
    out = {"total": total, "analysed": 0, "normal": 0, "suspicious": 0, "high_risk": 0, "unanalysed": 0, "value_by_currency": [], "flagged_value_by_currency": [],
           "activity": {"labels": [], "total": [], "flagged": []}, "hourly": [0] * 24, "risk_distribution": {"normal": 0, "suspicious": 0, "high_risk": 0},
           "rules": [], "top_accounts": [], "accounts": {"established": 0, "insufficient": 0}, "insights": [], "amount_bins": {"labels": [], "counts": []}}
    if df.empty:
        out["insights"].append("There are no transactions yet. Import a dataset or add a transaction to see analysis here.")
        return out
    analysed = df[df["analysed_at"].notna()]
    out["analysed"], out["unanalysed"] = len(analysed), total - len(analysed)
    for lvl in ("normal", "suspicious", "high_risk"):
        out[lvl] = int((analysed["risk_level"] == lvl).sum())
    out["risk_distribution"] = {k: out[k] for k in ("normal", "suspicious", "high_risk")}
    flagged = analysed[analysed["risk_level"].isin(["suspicious", "high_risk"])]
    out["value_by_currency"] = [{"currency": c, "value": round(float(v), 2)} for c, v in df.groupby("currency")["amount"].sum().items()]
    out["flagged_value_by_currency"] = [{"currency": c, "value": round(float(v), 2)} for c, v in flagged.groupby("currency")["amount"].sum().items()]

    end = df["local"].max().normalize()
    idx = pd.date_range(end - pd.Timedelta(days=days - 1), end, freq="D")
    day = df["local"].dt.normalize()
    tot = day.value_counts().reindex(idx, fill_value=0)
    fl = flagged["local"].dt.normalize().value_counts().reindex(idx, fill_value=0)
    out["activity"] = {"labels": [d.strftime("%d %b") for d in idx], "total": [int(x) for x in tot.to_numpy()], "flagged": [int(x) for x in fl.to_numpy()]}
    out["hourly"] = [int(x) for x in np.bincount(df["local"].dt.hour.to_numpy(), minlength=24)]

    # amount distribution on a log scale (NumPy histogram)
    amts = df["amount"].to_numpy()
    if len(amts) >= 2 and amts.max() > amts.min():
        edges = np.logspace(np.log10(max(amts.min(), 0.01)), np.log10(amts.max()), 9)
        edges[0], edges[-1] = amts.min(), amts.max()   # logspace rounding can leave the extremes just outside the bins
        counts, _ = np.histogram(amts, bins=edges)
        out["amount_bins"] = {"labels": [f"{edges[i]:,.0f}-{edges[i + 1]:,.0f}" for i in range(len(counts))], "counts": [int(c) for c in counts]}

    rule_counts = {}
    for reasons in flagged["explanations"]:
        for r in reasons or []:
            rule_counts[r["rule"]] = rule_counts.get(r["rule"], 0) + 1
    out["rules"] = [{"rule": k, "label": RULE_LABELS.get(k, k), "count": v} for k, v in sorted(rule_counts.items(), key=lambda kv: -kv[1])]
    if len(flagged):
        top = flagged.groupby("account_id").agg(count=("id", "count"), value=("amount", "sum"), max_score=("risk_score", "max")).sort_values(["count", "max_score"], ascending=False).head(5)
        out["top_accounts"] = [{"account_id": a, "flagged": int(r["count"]), "value": round(float(r["value"]), 2), "max_score": int(r["max_score"])} for a, r in top.iterrows()]
    per_acct = analysed.drop_duplicates("id").groupby("account_id")["baseline"].first().value_counts()
    out["accounts"] = {"established": int(per_acct.get("established", 0)), "insufficient": int(per_acct.get("insufficient", 0))}

    ins = []
    if out["unanalysed"]:
        ins.append(f"{out['unanalysed']} transaction(s) have not been analysed yet.")
    if len(analysed):
        pct = 100 * len(flagged) / len(analysed)
        ins.append(f"{len(flagged)} of {len(analysed)} analysed transactions ({pct:.1f}%) were flagged for review. Flagged means unusual, not proven fraudulent.")
    if out["rules"]:
        ins.append(f"The most common warning sign was '{out['rules'][0]['label']}' ({out['rules'][0]['count']} times).")
    h = int(np.argmax(out["hourly"]))
    ins.append(f"The busiest hour of the day is {h:02d}:00 to {h + 1:02d}:00.")
    if out["accounts"]["insufficient"]:
        ins.append(f"{out['accounts']['insufficient']} account(s) have too little history for a reliable personal baseline, so the checks that compare against a usual pattern were skipped for them.")
    if len(out["value_by_currency"]) > 1:
        ins.append("Transactions use more than one currency, so totals are shown per currency and are never added together.")
    out["insights"] = ins
    return out


def alert_counts(alert_qs):
    return {s: alert_qs.filter(status=s).count() for s, _ in FraudAlert.STATUS} | {
        "high": alert_qs.exclude(status="resolved").filter(severity="high").count(), "total": alert_qs.count()}
