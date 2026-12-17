"""Safe CSV/XLSX import: upload, guess columns, validate everything with Pandas, then import.

Uploaded files are untrusted. They are only ever parsed as data (never executed), size- and row-limited,
kept in a temporary file until the import is confirmed or cancelled, and then deleted.
"""
import hashlib
import re
import uuid
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from django.utils import timezone

from ..models import ImportBatch, Transaction

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 20000
ALLOWED = {".csv": "csv", ".xlsx": "xlsx"}

FIELDS = [  # key, label, required, help
    ("reference", "Transaction reference", True, "A unique code for each transaction, such as a receipt number."),
    ("account_id", "Customer or account", True, "Who the money belongs to, such as an account or phone number."),
    ("amount", "Amount", True, "How much money moved. Must be more than zero."),
    ("timestamp", "Date and time", True, "When it happened."),
    ("currency", "Currency", False, "A 3-letter code such as KES. Leave unmapped to use the default below."),
    ("tx_type", "Type", False, "Payment, transfer, withdrawal and so on."),
    ("status", "Status", False, "Completed, pending, failed or reversed."),
    ("counterparty", "Merchant or recipient", False, "Who was paid or who paid."),
    ("location", "Location", False, "Town or place."),
    ("channel", "Payment channel", False, "Mobile money, card, bank and so on."),
]
ALIASES = {
    "reference": ["reference", "ref", "transactionid", "txnid", "txid", "transactionref", "receipt", "receiptno", "id", "transactionreference", "mpesacode"],
    "account_id": ["account", "accountid", "accountnumber", "customer", "customerid", "msisdn", "phone", "phonenumber", "sender", "from", "accountno"],
    "amount": ["amount", "value", "sum", "transactionamount", "amountkes", "total"],
    "timestamp": ["timestamp", "date", "datetime", "time", "transactiondate", "transactiontime", "completiontime", "createdat"],
    "currency": ["currency", "ccy", "curr"],
    "tx_type": ["type", "transactiontype", "txtype", "category"],
    "status": ["status", "state", "result"],
    "counterparty": ["merchant", "recipient", "counterparty", "to", "receiver", "payee", "beneficiary", "details"],
    "location": ["location", "town", "city", "place", "branch", "region"],
    "channel": ["channel", "paymentchannel", "method", "paymentmethod", "medium"],
}
TYPE_WORDS = {"payment": "payment", "pay": "payment", "purchase": "payment", "paybill": "bill", "bill": "bill", "billpayment": "bill", "till": "payment",
              "transfer": "transfer", "send": "transfer", "sendmoney": "transfer", "withdrawal": "withdrawal", "withdraw": "withdrawal", "cashout": "withdrawal",
              "deposit": "deposit", "cashin": "deposit", "airtime": "airtime", "other": "other"}
STATUS_WORDS = {"completed": "completed", "complete": "completed", "success": "completed", "successful": "completed", "paid": "completed",
                "pending": "pending", "processing": "pending", "failed": "failed", "fail": "failed", "declined": "failed",
                "reversed": "reversed", "reversal": "reversed", "refunded": "reversed"}
CHANNEL_WORDS = {"mobilemoney": "mobile_money", "mpesa": "mobile_money", "mobile": "mobile_money", "card": "card", "visa": "card", "mastercard": "card",
                 "bank": "bank", "banktransfer": "bank", "eft": "bank", "agent": "agent", "online": "online", "web": "online", "ussd": "ussd", "other": "other"}
REF_RE = re.compile(r"^[\w\-./:#]+$")


class ImportRejected(Exception):
    """Raised with a message that is safe and useful to show to the user."""


def _norm(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def import_dir():
    d = Path(settings.MEDIA_ROOT) / "imports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_upload(owner, uploaded):
    ext = Path(uploaded.name).suffix.lower()
    if ext not in ALLOWED:
        raise ImportRejected("Only CSV and XLSX files can be imported. Save your spreadsheet as one of these and try again.")
    if uploaded.size == 0:
        raise ImportRejected("That file is empty.")
    if uploaded.size > MAX_BYTES:
        raise ImportRejected("That file is larger than the 10 MB limit.")
    data = b"".join(uploaded.chunks())
    if ext == ".xlsx":
        if not zipfile.is_zipfile(__import__("io").BytesIO(data)):
            raise ImportRejected("That file does not look like a real XLSX spreadsheet.")
        with zipfile.ZipFile(__import__("io").BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 100 * 1024 * 1024:
                raise ImportRejected("That spreadsheet expands to an unsafe size and was rejected.")
    name = f"{uuid.uuid4().hex}{ext}"
    (import_dir() / name).write_bytes(data)
    batch = ImportBatch.objects.create(owner=owner, filename=Path(uploaded.name).name[:255], file_format=ALLOWED[ext], file_sha256=hashlib.sha256(data).hexdigest(),
                                       stored_name=name, status="uploaded")
    try:
        batch.total_rows = len(load_frame(batch))
    except ImportRejected:
        discard(batch, "failed")
        raise
    batch.save(update_fields=["total_rows"])
    return batch


def load_frame(batch):
    path = import_dir() / batch.stored_name
    if not batch.stored_name or not path.exists():
        raise ImportRejected("The temporary copy of this upload is no longer available. Please upload the file again.")
    try:
        if batch.file_format == "csv":
            try:
                df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig", nrows=MAX_ROWS + 1, skipinitialspace=True)
            except UnicodeDecodeError:
                df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="latin-1", nrows=MAX_ROWS + 1, skipinitialspace=True)
        else:
            df = pd.read_excel(path, dtype=str, engine="openpyxl", nrows=MAX_ROWS + 1).fillna("")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError, zipfile.BadZipFile, KeyError) as exc:
        raise ImportRejected(f"The file could not be read as a table ({type(exc).__name__}). Check that it has a header row and consistent columns.") from exc
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty or len(df.columns) < 2:
        raise ImportRejected("The file has no data rows or fewer than two columns.")
    if len(df) > MAX_ROWS:
        raise ImportRejected(f"The file has more than {MAX_ROWS:,} rows. Split it into smaller files.")
    return df


def guess_mapping(columns):
    """Map our fields to the file's columns using common names. Returns {field: column or ''}."""
    by_norm = {_norm(c): c for c in columns}
    used, out = set(), {}
    for key, _l, _r, _h in FIELDS:
        out[key] = ""
        for alias in ALIASES[key]:
            col = by_norm.get(alias)
            if col and col not in used:
                out[key] = col
                used.add(col)
                break
    return out


def _clean_str(series):
    return series.astype(str).str.strip()


def _parse_amount(series):
    cleaned = series.astype(str).str.replace(r"[^\d.\-]", "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


def validate(df, mapping, defaults, owner, dayfirst=False):
    """Validate every row. Returns (valid_df, problems, summary). Pure data work with Pandas/NumPy."""
    missing = [lbl for key, lbl, req, _h in FIELDS if req and not mapping.get(key)]
    if missing:
        raise ImportRejected("Choose a column for: " + ", ".join(missing) + ".")
    for key, col in mapping.items():
        if col and col not in df.columns:
            raise ImportRejected(f"The column '{col}' is not in the file. Go back and check the column choices.")
    n = len(df)
    w = pd.DataFrame(index=df.index)
    for key, _l, _r, _h in FIELDS:
        col = mapping.get(key)
        w[key] = _clean_str(df[col]) if col else ""
    w["row"] = np.arange(n) + 2  # the spreadsheet row (row 1 is the header)
    reasons = pd.Series([[] for _ in range(n)], index=df.index, dtype=object)

    def reject(mask, text):
        for i in w.index[mask.to_numpy() if hasattr(mask, "to_numpy") else mask]:
            reasons[i].append(text)

    reject(w["reference"] == "", "Missing transaction reference.")
    reject((w["reference"] != "") & (w["reference"].str.len() > 64), "Reference is longer than 64 characters.")
    reject((w["reference"] != "") & (w["reference"].str.len() <= 64) & ~w["reference"].str.match(REF_RE), "Reference has characters that are not allowed.")
    reject(w["account_id"] == "", "Missing customer or account.")
    reject(w["account_id"].str.len() > 64, "Account is longer than 64 characters.")

    amount = _parse_amount(w["amount"])
    reject(w["amount"] == "", "Missing amount.")
    reject((w["amount"] != "") & amount.isna(), "Amount is not a number.")
    reject(amount.notna() & (amount <= 0), "Amount must be greater than zero.")
    reject(amount.notna() & (amount >= 1e12), "Amount is unrealistically large.")
    w["amount"] = amount.round(2)

    ts = pd.to_datetime(w["timestamp"].replace("", np.nan), errors="coerce", dayfirst=dayfirst, format="mixed")
    reject(w["timestamp"] == "", "Missing date and time.")
    reject((w["timestamp"] != "") & ts.isna(), "Date and time could not be understood.")
    tz = settings.TIME_ZONE
    if getattr(ts.dt, "tz", None) is None:
        ts = ts.dt.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
    else:
        ts = ts.dt.tz_convert(tz)
    now = pd.Timestamp(timezone.now())
    reject(ts.notna() & (ts > now + pd.Timedelta(days=1)), "Date is in the future.")
    reject(ts.notna() & (ts < pd.Timestamp("1990-01-01", tz=tz)), "Date is before 1990.")
    w["timestamp"] = ts

    default_cur = (defaults.get("currency") or "KES").upper()
    cur = w["currency"].str.upper().replace("", default_cur)
    reject(~cur.str.match(r"^[A-Z]{3}$"), "Currency must be a 3-letter code such as KES.")
    w["currency"] = cur

    def mapped(series, words, default, label, strict):
        norm = series.map(_norm)
        out = norm.map(words)
        blank = series == ""
        out = out.where(~blank, default)
        bad = out.isna()
        if strict:
            reject(bad, f"{label} is not recognised.")
        return out.fillna(default)

    w["tx_type"] = mapped(w["tx_type"], TYPE_WORDS, "other", "Type", False)
    w["channel"] = mapped(w["channel"], CHANNEL_WORDS, "other", "Channel", False)
    w["status"] = mapped(w["status"], STATUS_WORDS, defaults.get("status") or "completed", "Status", True)
    w["counterparty"] = w["counterparty"].str[:120]
    w["location"] = w["location"].str[:120]

    bad_so_far = reasons.map(len) > 0
    key = w["reference"].str.lower()
    cand = ~bad_so_far
    first_row = w[cand].groupby(key[cand])["row"].transform("min")
    is_dup = cand & (w["row"] != first_row.reindex(w.index))
    for i in w.index[is_dup]:
        reasons[i].append(f"Duplicate reference in the file (first used on row {int(first_row[i])}).")
    dup_counts = w[cand].groupby(key[cand]).size() - 1

    existing = set(Transaction.objects.filter(owner=owner, reference__in=list(w.loc[cand, "reference"].unique())).values_list("reference", flat=True))
    existing_l = {e.lower() for e in existing}
    already = cand & ~is_dup & key.isin(existing_l)
    for i in w.index[already]:
        reasons[i].append("This reference was already imported earlier.")

    ok = reasons.map(len) == 0
    valid = w[ok].copy()
    valid["duplicates_in_file"] = key[ok].map(dup_counts).fillna(0).astype(int)
    problems = [{"row": int(w.at[i, "row"]), "reference": w.at[i, "reference"][:64], "reasons": reasons[i]} for i in w.index[~ok]]
    summary = {"total": n, "valid": int(ok.sum()), "rejected": int((~ok).sum()), "duplicates_in_file": int(is_dup.sum()), "already_imported": int(already.sum()),
               "accounts": int(valid["account_id"].nunique())}
    return valid, problems, summary


def discard(batch, status):
    if batch.stored_name:
        try:
            (import_dir() / batch.stored_name).unlink(missing_ok=True)
        except OSError:
            pass
    batch.stored_name = ""
    batch.status = status
    batch.save(update_fields=["stored_name", "status"])


def commit(batch):
    """Re-validate and import. Never trusts an earlier preview."""
    from .analysis import analyse_owner
    df = load_frame(batch)
    valid, problems, summary = validate(df, batch.column_mapping, batch.defaults, batch.owner, dayfirst=bool(batch.defaults.get("dayfirst")))
    rows = [Transaction(owner=batch.owner, batch=batch, reference=r.reference, account_id=r.account_id, amount=r.amount, currency=r.currency,
                        tx_type=r.tx_type, timestamp=r.timestamp.to_pydatetime(), status=r.status, counterparty=r.counterparty, location=r.location,
                        channel=r.channel, source="import", duplicates_in_file=int(r.duplicates_in_file)) for r in valid.itertuples()]
    before = Transaction.objects.filter(owner=batch.owner).count()
    Transaction.objects.bulk_create(rows, batch_size=500, ignore_conflicts=True)
    imported = Transaction.objects.filter(owner=batch.owner).count() - before
    result = analyse_owner(batch.owner, account_ids=set(valid["account_id"]) if len(valid) else set())
    batch.imported_rows = imported
    batch.valid_rows = summary["valid"]
    batch.rejected_rows = summary["rejected"] + (summary["valid"] - imported)
    batch.duplicate_rows = summary["duplicates_in_file"] + summary["already_imported"]
    batch.flagged_rows = Transaction.objects.filter(batch=batch, risk_level__in=["suspicious", "high_risk"]).count()
    batch.problems = problems[:200]
    batch.completed_at = timezone.now()
    batch.save()
    discard(batch, "completed")
    return result


def cleanup_stale(hours=24):
    """Delete temporary uploads that were never confirmed."""
    cutoff = timezone.now() - __import__("datetime").timedelta(hours=hours)
    n = 0
    for b in ImportBatch.objects.filter(status__in=["uploaded", "validated"], created_at__lt=cutoff):
        discard(b, "cancelled")
        n += 1
    return n
