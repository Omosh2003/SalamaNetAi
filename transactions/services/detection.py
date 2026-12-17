"""Transparent, explainable transaction anomaly detection (Pandas + NumPy).

This is a rule engine, NOT machine learning. Every rule adds a fixed number of points; the score is the
sum (capped at 100). The score is a rule tally, NOT a probability that a transaction is fraudulent.
A flagged transaction is *unusual*, not proven fraudulent: a person must review it.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

DEFAULTS = {
    "min_history": 8,              # transactions an account needs before its own "normal" is trusted
    "z_threshold": 3.5,            # robust z-score above which an amount is unusually large for the account
    "z_points": 25, "z_points_extreme": 35,
    "large_amount": 500000,        # absolute amount that is always worth a look (in large_currency)
    "large_currency": "KES", "large_points": 20,
    "rapid_window_minutes": 10, "rapid_count": 4, "rapid_points": 25,
    "repeat_window_minutes": 120, "repeat_count": 3, "repeat_points": 20,
    "night_start": 0, "night_end": 5, "night_points": 10, "night_rare_points": 10, "night_rare_share": 0.10,
    "location_window_hours": 6, "location_points": 30,
    "frequency_multiple": 3, "frequency_min_count": 6, "frequency_min_days": 5, "frequency_points": 15,
    "new_recipient_points": 15, "new_recipient_percentile": 75,
    "duplicate_points": 15,
    "suspicious_at": 30, "high_risk_at": 60,
}

RULE_LABELS = {
    "large_vs_usual": "Much larger than this account's usual amounts",
    "large_absolute": "Very large amount",
    "rapid_sequence": "Many transactions in a few minutes",
    "repeated_payment": "Same payment repeated",
    "night_time": "Unusual time of day",
    "location_change": "Different place within a short time",
    "unusual_frequency": "Unusually busy day for this account",
    "new_recipient_large": "Large payment to a new recipient",
    "duplicate_reference": "Reference number used more than once in the file",
}

REQUIRED = ["id", "account_id", "currency", "amount", "timestamp"]


def merged_config(overrides: dict | None = None) -> dict:
    cfg = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k in DEFAULTS and v is not None:
            cfg[k] = type(DEFAULTS[k])(v)
    return cfg


def _window_counts(ts_seconds: np.ndarray, window_seconds: float) -> np.ndarray:
    """For sorted timestamps, how many events (including itself) fall in the window ending at each event."""
    left = np.searchsorted(ts_seconds, ts_seconds - window_seconds, side="left")
    return np.arange(len(ts_seconds)) - left + 1


def _fmt(amount, currency):
    return f"{currency} {amount:,.0f}" if float(amount).is_integer() else f"{currency} {amount:,.2f}"


def analyse(df: pd.DataFrame, config: dict | None = None, tz: str = "Africa/Nairobi") -> pd.DataFrame:
    """Score every row. Input columns: id, account_id, currency, amount(float), timestamp(tz-aware),
    optional counterparty, location, duplicates_in_file. Returns a frame indexed like the input with
    columns score (0-100), level, baseline, reasons (list of dicts)."""
    cfg = merged_config(config)
    out = pd.DataFrame(index=df.index, data={"score": 0, "level": "normal", "baseline": "insufficient"})
    out["reasons"] = [[] for _ in range(len(df))]
    if df.empty:
        return out

    d = df.copy()
    d["amount"] = d["amount"].astype(float)
    d["counterparty"] = d.get("counterparty", "").fillna("").astype(str).str.strip() if "counterparty" in d else ""
    d["location"] = d.get("location", "").fillna("").astype(str).str.strip() if "location" in d else ""
    d["duplicates_in_file"] = d["duplicates_in_file"].fillna(0).astype(int) if "duplicates_in_file" in d else 0
    d["ts"] = pd.to_datetime(d["timestamp"], utc=True)
    d["local"] = d["ts"].dt.tz_convert(tz)
    d["hour"] = d["local"].dt.hour
    d["epoch"] = d["ts"].astype("int64") // 10**9 if d["ts"].dtype.kind == "M" else d["ts"].astype("int64")
    d = d.sort_values(["account_id", "ts", "id"], kind="mergesort")

    points = {name: pd.Series(0, index=d.index, dtype=int) for name in RULE_LABELS}
    detail = {name: pd.Series("", index=d.index, dtype=object) for name in RULE_LABELS}

    # --- account baseline (robust: median and MAD, so one huge payment cannot hide itself) -----------------
    g = d.groupby(["account_id", "currency"])["amount"]
    n = g.transform("count")
    med = g.transform("median")
    mad = (d["amount"] - med).abs().groupby([d["account_id"], d["currency"]]).transform("median")
    scale = np.where(mad > 0, mad / 0.6745, np.maximum(0.1 * med, 1.0))
    z = (d["amount"] - med) / scale
    established = n >= cfg["min_history"]
    d["baseline"] = np.where(established, "established", "insufficient")

    m = established & (z >= cfg["z_threshold"])
    extreme = m & (z >= 2 * cfg["z_threshold"])
    points["large_vs_usual"] = np.where(extreme, cfg["z_points_extreme"], np.where(m, cfg["z_points"], 0))
    for i in d.index[m]:
        detail["large_vs_usual"][i] = (f"{_fmt(d.at[i, 'amount'], d.at[i, 'currency'])} is far above this account's typical amount of about "
                                       f"{_fmt(med[i], d.at[i, 'currency'])} (based on {int(n[i])} transactions).")

    big = (d["currency"] == cfg["large_currency"]) & (d["amount"] >= cfg["large_amount"])
    points["large_absolute"] = np.where(big, cfg["large_points"], 0)
    for i in d.index[big]:
        detail["large_absolute"][i] = f"The amount is at or above your alert limit of {_fmt(cfg['large_amount'], cfg['large_currency'])}."

    # --- speed rules, per account -----------------------------------------------------------------------------
    rapid_p = pd.Series(0, index=d.index)
    repeat_p = pd.Series(0, index=d.index)
    for acct, grp in d.groupby("account_id", sort=False):
        c = _window_counts(grp["epoch"].to_numpy(), cfg["rapid_window_minutes"] * 60)
        hit = c >= cfg["rapid_count"]
        for i, k, h in zip(grp.index, c, hit):
            if h:
                rapid_p[i] = cfg["rapid_points"]
                detail["rapid_sequence"][i] = f"This is transaction number {k} in {cfg['rapid_window_minutes']} minutes for this account."
    for (acct, amt, cp), grp in d.groupby(["account_id", "amount", d["counterparty"].str.lower()], sort=False):
        if len(grp) < cfg["repeat_count"]:
            continue
        c = _window_counts(grp["epoch"].to_numpy(), cfg["repeat_window_minutes"] * 60)
        for i, k in zip(grp.index, c):
            if k >= cfg["repeat_count"]:
                repeat_p[i] = cfg["repeat_points"]
                who = f" to {grp.at[i, 'counterparty']}" if grp.at[i, "counterparty"] else ""
                detail["repeated_payment"][i] = f"The same amount ({_fmt(amt, grp.at[i, 'currency'])}){who} was paid {k} times within {cfg['repeat_window_minutes']} minutes."
    points["rapid_sequence"], points["repeated_payment"] = rapid_p, repeat_p

    # --- time of day ------------------------------------------------------------------------------------------
    s, e = cfg["night_start"], cfg["night_end"]
    night = (d["hour"] >= s) & (d["hour"] < e) if s < e else (d["hour"] >= s) | (d["hour"] < e)
    acct_n = d.groupby("account_id")["amount"].transform("count")
    night_share = night.groupby(d["account_id"]).transform("mean")
    rare = night & (acct_n >= cfg["min_history"]) & (night_share <= cfg["night_rare_share"])
    points["night_time"] = np.where(night, cfg["night_points"], 0) + np.where(rare, cfg["night_rare_points"], 0)
    for i in d.index[night]:
        base = f"The transaction happened at {d.at[i, 'local']:%H:%M}, between {s:02d}:00 and {e:02d}:00."
        detail["night_time"][i] = base + (" This account rarely transacts at night." if rare[i] else "")

    # --- location change --------------------------------------------------------------------------------------
    d["loc_norm"] = d["location"].str.lower()
    known = d["loc_norm"] != ""
    lastloc = d["loc_norm"].where(known).groupby(d["account_id"]).transform(lambda x: x.ffill().shift(1))
    lastts = d["epoch"].where(known).groupby(d["account_id"]).transform(lambda x: x.ffill().shift(1))
    hours = (d["epoch"] - lastts) / 3600.0
    moved = known & lastloc.notna() & (lastloc != d["loc_norm"]) & (hours >= 0) & (hours <= cfg["location_window_hours"])
    points["location_change"] = np.where(moved, cfg["location_points"], 0)
    for i in d.index[moved]:
        detail["location_change"][i] = (f"The previous known location was different and only about {hours[i]:.1f} hours earlier, "
                                        f"so the account appears in two places in a short time. (We compare place names only, not distances.)")

    # --- unusual daily frequency ------------------------------------------------------------------------------
    d["day"] = d["local"].dt.date
    per_day = d.groupby(["account_id", "day"])["amount"].transform("count")
    daily = d.groupby(["account_id", "day"]).size().groupby("account_id")
    med_daily = daily.median()
    n_days = daily.size()
    d_med = d["account_id"].map(med_daily)
    d_days = d["account_id"].map(n_days)
    busy = (d_days >= cfg["frequency_min_days"]) & (per_day >= cfg["frequency_min_count"]) & (per_day >= cfg["frequency_multiple"] * d_med)
    points["unusual_frequency"] = np.where(busy, cfg["frequency_points"], 0)
    for i in d.index[busy]:
        detail["unusual_frequency"][i] = f"{int(per_day[i])} transactions on one day, compared with a typical day of about {d_med[i]:.0f}."

    # --- new recipient with a large amount --------------------------------------------------------------------
    has_cp = d["counterparty"] != ""
    first_seen = has_cp & (d.groupby(["account_id", d["counterparty"].str.lower()]).cumcount() == 0)
    p75 = g.transform(lambda x: np.percentile(x, cfg["new_recipient_percentile"]))
    newbig = first_seen & established & (d["amount"] > p75) & (z >= 1.0)
    points["new_recipient_large"] = np.where(newbig, cfg["new_recipient_points"], 0)
    for i in d.index[newbig]:
        detail["new_recipient_large"][i] = f"This is the first payment to '{d.at[i, 'counterparty']}' and the amount is on the high side for this account."

    dup = d["duplicates_in_file"] > 0
    points["duplicate_reference"] = np.where(dup, cfg["duplicate_points"], 0)
    for i in d.index[dup]:
        detail["duplicate_reference"][i] = f"{int(d.at[i, 'duplicates_in_file'])} other row(s) in the uploaded file used the same reference and were skipped."

    # --- combine ----------------------------------------------------------------------------------------------
    # Some rules produced position-based arrays; make every rule a label-aligned Series before combining.
    points = {k: (v if isinstance(v, pd.Series) else pd.Series(np.asarray(v), index=d.index)).astype(int) for k, v in points.items()}
    total = sum(points[k] for k in RULE_LABELS)
    score = total.clip(upper=100).astype(int)
    level = np.where(score >= cfg["high_risk_at"], "high_risk", np.where(score >= cfg["suspicious_at"], "suspicious", "normal"))
    out.loc[d.index, "score"] = score
    out.loc[d.index, "level"] = level
    out.loc[d.index, "baseline"] = d["baseline"]
    for i in d.index:
        reasons = []
        for rule in RULE_LABELS:
            pts = int(points[rule].loc[i])
            if pts:
                reasons.append({"rule": rule, "title": RULE_LABELS[rule], "points": pts, "detail": detail[rule][i]})
        out.at[i, "reasons"] = reasons
    return out


def plain_summary(level: str, score: int, reasons: list, baseline: str = "") -> str:
    if level == "normal":
        text = "Nothing unusual was found by the rules we run."
        if baseline == "insufficient":
            text += " This account has too little history to compare against, so the checks that rely on a usual pattern could not be applied."
        return text
    word = "High risk" if level == "high_risk" else "Suspicious"
    return f"{word}: this transaction is significantly different from the available transaction patterns ({len(reasons)} warning sign{'s' if len(reasons) != 1 else ''})."


def recommended_action(level: str) -> str:
    if level == "high_risk":
        return "Pause or hold the payment if it is still possible, contact the account holder through a number you already trust, and record what you find."
    if level == "suspicious":
        return "Review the reasons below and confirm the transaction with the account holder before treating it as genuine or fraudulent."
    return "No action needed."
