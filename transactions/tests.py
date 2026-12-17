import csv
import io
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction as dbtx
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts import roles
from accounts.models import AuditLog

from .models import FraudAlert, ImportBatch, Transaction
from .services import analytics, detection, importer, reports
from .services.analysis import analyse_owner

User = get_user_model()
PW = "Str0ng-Passw0rd!x"
TZ = "Africa/Nairobi"
SAMPLE = Path(settings.BASE_DIR) / "sample_data"


class IsolatedMedia:
    """Uploads go to a throw-away folder so tests never touch (or depend on) the real media directory."""
    def setUp(self):
        import shutil, tempfile
        self._tmp = tempfile.mkdtemp()
        ov = override_settings(MEDIA_ROOT=self._tmp); ov.enable()
        self.addCleanup(ov.disable); self.addCleanup(shutil.rmtree, self._tmp, True)
        super().setUp()


def mkuser(name, role=roles.STANDARD):
    u = User.objects.create_user(name, f"{name}@example.com", PW)
    roles.set_role(u, role)
    return u


def api(u):
    from django.core.cache import cache
    cache.clear()   # throttle counters live in the cache; keep tests independent
    c = APIClient(); c.force_authenticate(u); return c


def T(day, hh, mm=0):
    return pd.Timestamp(f"2026-11-{day:02d} {hh:02d}:{mm:02d}", tz=TZ).tz_convert("UTC")


def history(acct="A1", n=12, amount=1000, cp="Shop", loc="Nairobi", start_id=0):
    """n ordinary daytime transactions on n consecutive days."""
    rng = np.random.default_rng(5)
    return [dict(id=start_id + k, account_id=acct, currency="KES", amount=float(amount + rng.integers(-60, 60)), timestamp=T(1 + k, 10, 15), counterparty=cp, location=loc) for k in range(n)]


def run(rows, cfg=None):
    df = pd.DataFrame(rows); df.index = df["id"].to_numpy()
    return detection.analyse(df, cfg, tz=TZ)


def rules(res, i):
    return {r["rule"]: r["points"] for r in res.at[i, "reasons"]}


class DetectionRuleTests(TestCase):
    def test_ordinary_history_is_normal(self):
        res = run(history())
        self.assertTrue((res["level"] == "normal").all())
        self.assertTrue((res["baseline"] == "established").all())

    def test_much_larger_than_usual_needs_history(self):
        rows = history() + [dict(id=99, account_id="A1", currency="KES", amount=45000.0, timestamp=T(20, 11), counterparty="Shop", location="Nairobi")]
        self.assertIn("large_vs_usual", rules(run(rows), 99))
        short = history(n=4) + [dict(id=99, account_id="A1", currency="KES", amount=45000.0, timestamp=T(20, 11), counterparty="Shop", location="Nairobi")]
        r = run(short)
        self.assertNotIn("large_vs_usual", rules(r, 99))
        self.assertEqual(r.at[99, "baseline"], "insufficient")     # honest: no baseline was invented

    def test_absolute_limit_applies_to_configured_currency_only(self):
        a = run([dict(id=1, account_id="X", currency="KES", amount=600000.0, timestamp=T(5, 12))])
        self.assertEqual(rules(a, 1), {"large_absolute": 20})
        b = run([dict(id=1, account_id="X", currency="USD", amount=600000.0, timestamp=T(5, 12))])
        self.assertEqual(rules(b, 1), {})
        c = run([dict(id=1, account_id="X", currency="KES", amount=600000.0, timestamp=T(5, 12))], {"large_amount": 1000000})
        self.assertEqual(rules(c, 1), {})

    def test_rapid_sequence_flags_fourth_and_later(self):
        rows = [dict(id=k, account_id="R", currency="KES", amount=100.0 + k * 7, timestamp=T(5, 12, k), counterparty=f"P{k}") for k in range(6)]
        res = run(rows)
        self.assertEqual([k for k in range(6) if "rapid_sequence" in rules(res, k)], [3, 4, 5])
        self.assertIn("transaction number 4", res.at[3, "reasons"][0]["detail"])

    def test_repeated_identical_payment(self):
        rows = [dict(id=k, account_id="R", currency="KES", amount=7500.0, timestamp=T(5, 11, 10 * k), counterparty="Fuel") for k in range(4)]
        res = run(rows)
        self.assertEqual([k for k in range(4) if "repeated_payment" in rules(res, k)], [2, 3])

    def test_repeat_rule_does_not_mix_recipients(self):
        rows = [dict(id=k, account_id="R", currency="KES", amount=7500.0, timestamp=T(5, 11, 10 * k), counterparty=f"Shop{k}") for k in range(4)]
        self.assertTrue(all("repeated_payment" not in rules(run(rows), k) for k in range(4)))

    def test_night_time_and_rare_for_account(self):
        rows = history() + [dict(id=99, account_id="A1", currency="KES", amount=1000.0, timestamp=T(20, 2, 30), counterparty="Shop", location="Nairobi")]
        r = rules(run(rows), 99)
        self.assertEqual(r["night_time"], 20)          # 10 for night + 10 because this account never transacts at night
        r2 = rules(run([dict(id=1, account_id="Z", currency="KES", amount=500.0, timestamp=T(5, 2, 30))]), 1)
        self.assertEqual(r2["night_time"], 10)         # no history, so no "rare for this account" claim

    def test_night_window_uses_local_time_not_utc(self):
        # 22:30 UTC is 01:30 in Nairobi (night); 05:30 UTC is 08:30 (day)
        r = run([dict(id=1, account_id="Z", currency="KES", amount=5.0, timestamp=pd.Timestamp("2026-11-05 22:30", tz="UTC")),
                 dict(id=2, account_id="Z", currency="KES", amount=5.0, timestamp=pd.Timestamp("2026-11-06 05:30", tz="UTC"))])
        self.assertIn("night_time", rules(r, 1)); self.assertNotIn("night_time", rules(r, 2))

    def test_location_change_within_window_is_suspicious_alone(self):
        rows = [dict(id=1, account_id="L", currency="KES", amount=2100.0, timestamp=T(5, 9), location="Nairobi"),
                dict(id=2, account_id="L", currency="KES", amount=2300.0, timestamp=T(5, 11, 5), location="Mombasa")]
        res = run(rows)
        self.assertEqual(rules(res, 2), {"location_change": 30})
        self.assertEqual(res.at[2, "level"], "suspicious")
        self.assertIn("place names only", res.at[2, "reasons"][0]["detail"])   # honest about the limits
        far = run([rows[0], dict(rows[1], timestamp=T(6, 11))])
        self.assertNotIn("location_change", rules(far, 2))

    def test_unusual_daily_frequency(self):
        rows = []
        for d in range(1, 8):
            for k in range(2):
                rows.append(dict(id=d * 100 + k, account_id="F", currency="KES", amount=300.0 + k * 11 + d, timestamp=T(d, 9 + k * 3), counterparty=f"S{k}"))
        for k in range(9):
            rows.append(dict(id=900 + k, account_id="F", currency="KES", amount=250.0 + k * 13, timestamp=T(10, 8 + k, 5 + k), counterparty=f"S{k}"))
        res = run(rows)
        self.assertTrue(any("unusual_frequency" in rules(res, 900 + k) for k in range(9)))
        self.assertTrue(all("unusual_frequency" not in rules(res, d * 100) for d in range(1, 8)))

    def test_new_recipient_with_large_amount(self):
        rows = history(cp="Shop") + [dict(id=99, account_id="A1", currency="KES", amount=9000.0, timestamp=T(20, 11), counterparty="Stranger", location="Nairobi")]
        self.assertIn("new_recipient_large", rules(run(rows), 99))

    def test_duplicate_reference_rule(self):
        r = run([dict(id=1, account_id="D", currency="KES", amount=50.0, timestamp=T(5, 12), duplicates_in_file=2)])
        self.assertEqual(rules(r, 1), {"duplicate_reference": 15})

    def test_score_is_sum_of_reasons_and_capped(self):
        rows = history() + [dict(id=99, account_id="A1", currency="KES", amount=900000.0, timestamp=T(20, 2, 30), counterparty="Stranger", location="Mombasa", duplicates_in_file=1)]
        res = run(rows)
        self.assertEqual(res.at[99, "score"], min(100, sum(r["points"] for r in res.at[99, "reasons"])))
        capped = run(rows, {"z_points_extreme": 90, "large_points": 90})
        self.assertEqual(capped.at[99, "score"], 100)

    def test_thresholds_and_configuration(self):
        rows = [dict(id=1, account_id="X", currency="KES", amount=600000.0, timestamp=T(5, 12))]
        self.assertEqual(run(rows).at[1, "level"], "normal")                                   # 20 points < 30
        self.assertEqual(run(rows, {"suspicious_at": 15}).at[1, "level"], "suspicious")
        self.assertEqual(run(rows, {"suspicious_at": 10, "high_risk_at": 20}).at[1, "level"], "high_risk")
        self.assertEqual(detection.merged_config({"nonsense": 1})["suspicious_at"], 30)       # unknown keys ignored

    def test_results_do_not_depend_on_row_order(self):
        rows = history() + [dict(id=99, account_id="A1", currency="KES", amount=45000.0, timestamp=T(20, 2, 30), counterparty="New", location="Mombasa")]
        a = run(rows)
        df = pd.DataFrame(rows).sample(frac=1, random_state=11); df.index = df["id"].to_numpy()
        b = detection.analyse(df, tz=TZ)
        for i in a.index:
            self.assertEqual(a.at[i, "score"], b.at[i, "score"])
            self.assertEqual([r["rule"] for r in a.at[i, "reasons"]], [r["rule"] for r in b.at[i, "reasons"]])

    def test_accounts_and_currencies_are_analysed_separately(self):
        rows = history("A1") + history("B2", amount=90000, start_id=100)
        self.assertTrue((run(rows)["level"] == "normal").all())    # 90,000 is normal for B2 even though huge for A1

    def test_pandas_and_numpy_are_genuinely_used(self):
        rows = history() + [dict(id=99, account_id="A1", currency="KES", amount=1000.0, timestamp=T(20, 11))]
        with mock.patch.object(np, "searchsorted", wraps=np.searchsorted) as ss, mock.patch.object(np, "where", wraps=np.where) as wh:
            res = run(rows)
        self.assertIsInstance(res, pd.DataFrame)
        self.assertGreater(ss.call_count, 0)
        self.assertGreater(wh.call_count, 0)

    def test_empty_input(self):
        self.assertEqual(len(detection.analyse(pd.DataFrame(columns=detection.REQUIRED))), 0)

    def test_wording_never_claims_fraud(self):
        for level in ("normal", "suspicious", "high_risk"):
            text = (detection.plain_summary(level, 50, [{}], "insufficient") + detection.recommended_action(level)).lower()
            self.assertNotIn("is fraud", text); self.assertNotIn("fraudulent transaction", text)
        self.assertIn("significantly different", detection.plain_summary("high_risk", 80, [{}]))
        self.assertIn("too little history", detection.plain_summary("normal", 0, [], "insufficient"))


class ModelConstraintTests(TestCase):
    def setUp(self):
        self.u = mkuser("fin", roles.FINANCE)

    def make(self, **kw):
        d = dict(owner=self.u, reference="R1", account_id="A", amount=Decimal("10.00"), timestamp=timezone.now()); d.update(kw)
        return Transaction.objects.create(**d)

    def test_reference_unique_per_owner_not_globally(self):
        self.make()
        with self.assertRaises(IntegrityError), dbtx.atomic():
            self.make()
        self.make(owner=mkuser("fin2", roles.FINANCE))     # another owner may reuse it

    def test_amount_must_be_positive_in_database(self):
        for bad in (Decimal("0"), Decimal("-5")):
            with self.assertRaises(IntegrityError), dbtx.atomic():
                self.make(reference=f"B{bad}", amount=bad)

    def test_risk_score_cannot_exceed_100(self):
        with self.assertRaises(IntegrityError), dbtx.atomic():
            self.make(reference="S", risk_score=101)

    def test_validators(self):
        t = Transaction(owner=self.u, reference="bad ref!", account_id="A", amount=Decimal("1"), timestamp=timezone.now(), currency="kes")
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError) as cm:
            t.full_clean()
        self.assertTrue({"reference", "currency"} <= set(cm.exception.message_dict))


class ImporterTests(IsolatedMedia, TestCase):
    def setUp(self):
        super().setUp()
        self.u = mkuser("fin", roles.FINANCE)

    def upload(self, name, data):
        return importer.store_upload(self.u, SimpleUploadedFile(name, data))

    def csv(self, rows, header="Receipt No,Account,Amount (KES),Completion Time,Type,Status,Recipient,Town,Channel"):
        return (header + "\n" + "\n".join(rows) + "\n").encode()

    def test_guess_mapping_recognises_common_names(self):
        m = importer.guess_mapping(["Receipt No", "Account", "Amount (KES)", "Completion Time", "Type", "Status", "Recipient", "Town", "Channel", "Currency"])
        self.assertEqual({k: v for k, v in m.items() if v}, {"reference": "Receipt No", "account_id": "Account", "amount": "Amount (KES)", "timestamp": "Completion Time",
                         "tx_type": "Type", "status": "Status", "counterparty": "Recipient", "location": "Town", "channel": "Channel", "currency": "Currency"})
        self.assertEqual(importer.guess_mapping(["a", "b"])["amount"], "")

    def test_every_rejection_reason(self):
        data = self.csv(["OK1,ACC1,1500,2026-11-05 10:00:00,Payment,Completed,Shop,Nairobi,M-Pesa",
                         ",ACC1,10,2026-11-05 10:00:00,Payment,Completed,,,",            # missing reference
                         "BAD2,ACC1,abc,2026-11-05 10:00:00,Payment,Completed,,,",       # amount not a number
                         "BAD3,ACC1,-5,2026-11-05 10:00:00,Payment,Completed,,,",        # not positive
                         "BAD4,ACC1,10,not a date,Payment,Completed,,,",                 # date
                         "BAD5,ACC1,10,2099-01-01 00:00:00,Payment,Completed,,,",        # future
                         "BAD6,ACC1,10,2026-11-05 10:00:00,Payment,Mystery,,,",          # status
                         "BAD7,,10,2026-11-05 10:00:00,Payment,Completed,,,",            # missing account
                         "bad ref,ACC1,10,2026-11-05 10:00:00,Payment,Completed,,,",     # reference characters
                         "OK1,ACC1,99,2026-11-05 11:00:00,Payment,Completed,,,"])        # duplicate reference in file
        b = self.upload("t.csv", data); df = importer.load_frame(b)
        valid, problems, s = importer.validate(df, importer.guess_mapping(list(df.columns)), {"currency": "KES"}, self.u)
        self.assertEqual((s["total"], s["valid"], s["rejected"], s["duplicates_in_file"]), (10, 1, 9, 1))
        text = " ".join(" ".join(p["reasons"]) for p in problems)
        for phrase in ("Missing transaction reference", "not a number", "greater than zero", "could not be understood", "in the future", "Status is not recognised",
                       "Missing customer", "not allowed", "Duplicate reference"):
            self.assertIn(phrase, text)
        self.assertEqual([p["row"] for p in problems][0], 3)        # spreadsheet row numbers (header is row 1)
        self.assertEqual(valid.iloc[0]["duplicates_in_file"], 1)

    def test_amount_formats_and_currency_default(self):
        b = self.upload("t.csv", self.csv(["A1,ACC,\"KES 1,250.50\",2026-11-05 10:00,Payment,Success,,,"]))
        df = importer.load_frame(b)
        valid, problems, s = importer.validate(df, importer.guess_mapping(list(df.columns)), {"currency": "ugx"}, self.u)
        self.assertEqual(problems, [])
        self.assertEqual((float(valid.iloc[0]["amount"]), valid.iloc[0]["currency"], valid.iloc[0]["status"]), (1250.5, "UGX", "completed"))

    def test_dayfirst_option(self):
        b = self.upload("t.csv", self.csv(["A1,ACC,10,05/11/2026 10:00,Payment,Completed,,,"]))
        df = importer.load_frame(b); m = importer.guess_mapping(list(df.columns))
        us, _, _ = importer.validate(df, m, {}, self.u, dayfirst=False)
        eu, _, _ = importer.validate(df, m, {}, self.u, dayfirst=True)
        self.assertEqual((us.iloc[0]["timestamp"].month, eu.iloc[0]["timestamp"].month), (5, 11))

    def test_naive_times_are_interpreted_in_local_timezone(self):
        b = self.upload("t.csv", self.csv(["A1,ACC,10,2026-11-05 10:00:00,Payment,Completed,,,"]))
        df = importer.load_frame(b)
        valid, _, _ = importer.validate(df, importer.guess_mapping(list(df.columns)), {}, self.u)
        self.assertEqual(valid.iloc[0]["timestamp"].utcoffset(), timedelta(hours=3))

    def test_missing_required_mapping_and_bad_column(self):
        b = self.upload("t.csv", self.csv(["A1,ACC,10,2026-11-05 10:00,Payment,Completed,,,"])); df = importer.load_frame(b)
        with self.assertRaisesMessage(importer.ImportRejected, "Choose a column for"):
            importer.validate(df, {"reference": "Receipt No"}, {}, self.u)
        m = importer.guess_mapping(list(df.columns)); m["amount"] = "Nope"
        with self.assertRaisesMessage(importer.ImportRejected, "not in the file"):
            importer.validate(df, m, {}, self.u)

    def test_upload_rejections(self):
        for name, data, msg in [("x.exe", b"MZ", "Only CSV and XLSX"), ("x.xls", b"a", "Only CSV and XLSX"), ("e.csv", b"", "empty"),
                                ("big.csv", b"a,b\n" + b"1,2\n" * (4 * 1024 * 1024), "10 MB"), ("fake.xlsx", b"not a zip", "real XLSX"),
                                ("one.csv", b"onlyheader\n", "no data rows"), ("hdr.csv", b"a,b\n", "no data rows")]:
            with self.assertRaisesMessage(importer.ImportRejected, msg):
                self.upload(name, data)
        self.assertEqual(ImportBatch.objects.filter(status="uploaded").count(), 0)   # nothing left half-created
        self.assertEqual(list(importer.import_dir().glob("*")) if importer.import_dir().exists() else [], [])

    def test_row_limit(self):
        with mock.patch.object(importer, "MAX_ROWS", 3):
            with self.assertRaisesMessage(importer.ImportRejected, "more than"):
                self.upload("r.csv", self.csv([f"A{k},ACC,10,2026-11-05 10:00,Payment,Completed,,," for k in range(5)]))

    def test_latin1_csv_and_xlsx_are_read(self):
        b = self.upload("l.csv", "Receipt No,Account,Amount,Time\nR1,Café,10,2026-11-05 10:00\n".encode("latin-1"))
        self.assertEqual(importer.load_frame(b).iloc[0]["Account"], "Café")
        buf = io.BytesIO(); pd.DataFrame({"Receipt No": ["X1"], "Account": ["A"], "Amount": [5], "Time": ["2026-11-05 10:00"]}).to_excel(buf, index=False)
        xb = self.upload("x.xlsx", buf.getvalue())
        self.assertEqual(importer.load_frame(xb).iloc[0]["Receipt No"], "X1")

    def test_commit_imports_analyses_and_deletes_temp_file(self):
        b = self.upload("s.csv", (SAMPLE / "synthetic_transactions.csv").read_bytes())
        df = importer.load_frame(b); b.column_mapping = importer.guess_mapping(list(df.columns)); b.defaults = {"currency": "KES"}; b.status = "validated"; b.save()
        stored = importer.import_dir() / b.stored_name
        self.assertTrue(stored.exists())
        importer.commit(b); b.refresh_from_db()
        self.assertEqual((b.status, b.imported_rows, b.rejected_rows, b.stored_name), ("completed", 300, 6, ""))
        self.assertFalse(stored.exists())
        self.assertEqual(Transaction.objects.filter(owner=self.u).count(), 300)
        self.assertTrue(Transaction.objects.filter(owner=self.u, analysed_at__isnull=True).count() == 0)

    def test_reimport_skips_existing_references(self):
        data = self.csv(["A1,ACC,10,2026-11-05 10:00,Payment,Completed,,,", "A2,ACC,10,2026-11-05 11:00,Payment,Completed,,,"])
        for _ in range(2):
            b = self.upload("r.csv", data); df = importer.load_frame(b)
            b.column_mapping = importer.guess_mapping(list(df.columns)); b.save(); importer.commit(b); b.refresh_from_db()
        self.assertEqual(Transaction.objects.filter(owner=self.u).count(), 2)
        self.assertEqual((b.imported_rows, b.rejected_rows), (0, 2))

    def test_discard_and_stale_cleanup(self):
        b = self.upload("s.csv", self.csv(["A1,ACC,10,2026-11-05 10:00,Payment,Completed,,,"]))
        path = importer.import_dir() / b.stored_name
        ImportBatch.objects.filter(pk=b.pk).update(created_at=timezone.now() - timedelta(hours=30))
        self.assertEqual(importer.cleanup_stale(24), 1)
        self.assertFalse(path.exists())
        b.refresh_from_db(); self.assertEqual(b.status, "cancelled")

    def test_no_formula_execution_or_injection_on_import(self):
        b = self.upload("f.csv", self.csv(["A1,ACC,10,2026-11-05 10:00,Payment,Completed,\"=HYPERLINK(\"\"http://x\"\")\",,"]))
        df = importer.load_frame(b); b.column_mapping = importer.guess_mapping(list(df.columns)); b.save(); importer.commit(b)
        t = Transaction.objects.get(owner=self.u)
        self.assertTrue(t.counterparty.startswith("="))           # stored as inert text
        data = reports.build_csv(Transaction.objects.filter(owner=self.u))
        self.assertIn("'=HYPERLINK", data)                           # neutralised on the way out


class AnalysisAndAlertTests(TestCase):
    def setUp(self):
        self.u = mkuser("fin", roles.FINANCE)
        for r in history():
            Transaction.objects.create(owner=self.u, reference=f"H{r['id']}", account_id="A1", amount=Decimal(str(r["amount"])), timestamp=r["timestamp"].to_pydatetime(), counterparty="Shop", location="Nairobi")
        analyse_owner(self.u)

    def test_history_alone_creates_no_alerts(self):
        self.assertEqual(FraudAlert.objects.count(), 0)
        self.assertTrue(all(t.risk_level == "normal" for t in Transaction.objects.all()))

    def test_unusual_transaction_creates_alert_then_clears_when_fixed(self):
        t = Transaction.objects.create(owner=self.u, reference="BIG", account_id="A1", amount=Decimal("90000"), timestamp=T(20, 2, 30).to_pydatetime(), counterparty="New", location="Mombasa")
        res = analyse_owner(self.u, {"A1"})
        t.refresh_from_db()
        self.assertEqual(res["alerts_created"], 1)
        self.assertIn(t.risk_level, ("suspicious", "high_risk"))
        a = t.alert
        self.assertEqual((a.status, a.severity in ("medium", "high"), a.events.count()), ("open", True, 1))
        self.assertTrue(a.reasons and a.recommended_action)
        t.amount = Decimal("1000"); t.timestamp = T(20, 11).to_pydatetime(); t.counterparty = "Shop"; t.location = "Nairobi"; t.save()
        res = analyse_owner(self.u, {"A1"})
        a.refresh_from_db()
        self.assertEqual((a.status, a.resolution, res["alerts_cleared"]), ("resolved", "auto_cleared", 1))

    def test_analyst_decision_is_preserved_on_reanalysis(self):
        t = Transaction.objects.create(owner=self.u, reference="BIG", account_id="A1", amount=Decimal("90000"), timestamp=T(20, 2, 30).to_pydatetime(), counterparty="New", location="Mombasa")
        analyse_owner(self.u, {"A1"}); a = t.alert
        a.status, a.resolution = "resolved", "confirmed_fraud"; a.save()
        analyse_owner(self.u, {"A1"}); a.refresh_from_db()
        self.assertEqual((a.status, a.resolution), ("resolved", "confirmed_fraud"))
        self.assertEqual(FraudAlert.objects.filter(transaction=t).count(), 1)

    def test_analysis_is_scoped_to_one_owner(self):
        other = mkuser("fin2", roles.FINANCE)
        Transaction.objects.create(owner=other, reference="O1", account_id="A1", amount=Decimal("5"), timestamp=T(3, 9).to_pydatetime())
        analyse_owner(self.u)
        self.assertIsNone(Transaction.objects.get(owner=other).analysed_at)

    def test_custom_settings_change_results(self):
        from .models import DetectionSettings
        Transaction.objects.create(owner=self.u, reference="MID", account_id="A1", amount=Decimal("700000"), timestamp=T(20, 11).to_pydatetime(), counterparty="Shop", location="Nairobi")
        analyse_owner(self.u, {"A1"})
        self.assertEqual(Transaction.objects.get(reference="MID").risk_level, "suspicious")      # 35 + 20 points
        DetectionSettings.objects.create(owner=self.u, values={"suspicious_at": 90, "high_risk_at": 95})
        analyse_owner(self.u, {"A1"})
        self.assertEqual(Transaction.objects.get(reference="MID").risk_level, "normal")


class AnalyticsAndReportTests(IsolatedMedia, TestCase):
    def setUp(self):
        super().setUp()
        self.u = mkuser("fin", roles.FINANCE)
        b = importer.store_upload(self.u, SimpleUploadedFile("s.csv", (SAMPLE / "synthetic_transactions.csv").read_bytes()))
        df = importer.load_frame(b); b.column_mapping = importer.guess_mapping(list(df.columns)); b.save(); importer.commit(b)

    def test_summary_matches_database(self):
        s = analytics.summary(Transaction.objects.filter(owner=self.u))
        qs = Transaction.objects.filter(owner=self.u)
        self.assertEqual(s["total"], 300)
        self.assertEqual((s["normal"], s["suspicious"], s["high_risk"]), tuple(qs.filter(risk_level=l).count() for l in ("normal", "suspicious", "high_risk")))
        self.assertEqual(s["normal"] + s["suspicious"] + s["high_risk"], s["analysed"])
        self.assertAlmostEqual(s["value_by_currency"][0]["value"], float(sum(t.amount for t in qs)), places=2)
        flagged = float(sum(t.amount for t in qs.exclude(risk_level="normal")))
        self.assertAlmostEqual(s["flagged_value_by_currency"][0]["value"], flagged, places=2)
        self.assertEqual(sum(s["hourly"]), 300)
        self.assertEqual(sum(s["amount_bins"]["counts"]), 300)
        self.assertEqual(sum(s["activity"]["total"]), 300)       # every transaction falls inside the 30-day window of this dataset
        self.assertTrue(any("Flagged means unusual" in i for i in s["insights"]))
        self.assertEqual(s["accounts"]["insufficient"], 1)           # ACC-SYN-007 has four transactions only

    def test_empty_state_has_no_invented_numbers(self):
        s = analytics.summary(Transaction.objects.filter(owner=mkuser("empty", roles.FINANCE)))
        self.assertEqual((s["total"], s["suspicious"], s["value_by_currency"]), (0, 0, []))
        self.assertIn("no transactions yet", s["insights"][0])

    def test_matplotlib_produces_real_png_charts(self):
        s = analytics.summary(Transaction.objects.filter(owner=self.u))
        for fn in (reports.chart_risk, reports.chart_activity, reports.chart_amounts):
            png = fn(s)
            self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertGreater(len(png), 3000)

    def test_pdf_report_embeds_the_charts(self):
        s = analytics.summary(Transaction.objects.filter(owner=self.u))
        pdf = reports.build_pdf(s, "Fin Analyst", 3)
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertGreaterEqual(pdf.count(b"/Subtype /Image"), 3)
        self.assertGreater(len(pdf), 20000)


class TransactionAPITests(TestCase):
    def setUp(self):
        self.fin = mkuser("fin", roles.FINANCE); self.fin2 = mkuser("fin2", roles.FINANCE)
        self.std = mkuser("std"); self.sec = mkuser("sec", roles.SECURITY); self.adm = mkuser("adm", roles.ADMIN)
        self.c = api(self.fin)

    def payload(self, **kw):
        d = {"reference": "API-1", "account_id": "ACC-1", "amount": "1200.00", "currency": "kes", "tx_type": "payment", "timestamp": "2026-11-05T10:00:00+03:00",
             "status": "completed", "counterparty": "Shop", "location": "Nairobi", "channel": "mobile_money"}
        d.update(kw); return d

    def test_permission_matrix(self):
        urls = [reverse(n) for n in ("api-transactions", "api-transactions-analytics", "api-alerts", "api-imports", "api-transactions-export", "api-transactions-report")]
        for who, ok in [(self.fin, True), (self.adm, True), (self.std, False), (self.sec, False)]:
            for u in urls:
                self.assertEqual(api(who).get(u).status_code == 200, ok, f"{who.username} {u}")
        for u in urls:
            self.assertEqual(APIClient().get(u).status_code, 403)       # anonymous (session auth returns 403 for APIs)
        r = api(self.std).get(reverse("api-transactions"))
        self.assertIn("financial fraud tools", r.data["detail"])

    def test_create_validates_and_analyses(self):
        r = self.c.post(reverse("api-transactions"), self.payload(), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["currency"], r.data["risk_level"], r.data["baseline"]), ("KES", "normal", "insufficient"))
        self.assertIn("too little history", Transaction.objects.get().explanations == [] and r.data["summary"])
        self.assertTrue(AuditLog.objects.filter(action="transaction_create", actor=self.fin).exists())

    def test_create_rejects_bad_input(self):
        bad = {"amount": "-5", "currency": "KENYA", "reference": "bad ref!", "timestamp": "nope", "tx_type": "gift", "account_id": ""}
        r = self.c.post(reverse("api-transactions"), self.payload(**bad), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertTrue({"amount", "currency", "reference", "timestamp", "tx_type", "account_id"} <= set(r.data))
        self.assertEqual(Transaction.objects.count(), 0)
        self.c.post(reverse("api-transactions"), self.payload(), format="json")
        dup = self.c.post(reverse("api-transactions"), self.payload(reference="api-1"), format="json")
        self.assertEqual(dup.status_code, 400); self.assertIn("reference", dup.data)

    def test_user_isolation(self):
        t = self.c.post(reverse("api-transactions"), self.payload(), format="json").data["id"]
        other = api(self.fin2)
        self.assertEqual(other.get(reverse("api-transactions")).data["count"], 0)
        self.assertEqual(other.get(reverse("api-transaction-detail", args=[t])).status_code, 404)
        self.assertEqual(other.patch(reverse("api-transaction-detail", args=[t]), {"amount": "1"}, format="json").status_code, 404)
        self.assertEqual(other.delete(reverse("api-transaction-detail", args=[t])).status_code, 404)
        self.assertEqual(other.post(reverse("api-transaction-reanalyse", args=[t])).status_code, 404)
        self.assertEqual(Transaction.objects.count(), 1)

    def test_admin_can_view_all_but_not_edit_others(self):
        t = self.c.post(reverse("api-transactions"), self.payload(), format="json").data["id"]
        a = api(self.adm)
        self.assertEqual(a.get(reverse("api-transactions")).data["count"], 1)
        self.assertEqual(a.get(reverse("api-transaction-detail", args=[t])).status_code, 200)
        self.assertEqual(a.patch(reverse("api-transaction-detail", args=[t]), {"amount": "1"}, format="json").status_code, 404)   # view-only on others' data

    def test_update_and_delete_reanalyse_and_audit(self):
        for k in range(12):
            self.c.post(reverse("api-transactions"), self.payload(reference=f"H{k}", amount=str(1000 + k * 5), timestamp=f"2026-11-{k + 1:02d}T10:15:00+03:00"), format="json")
        big = self.c.post(reverse("api-transactions"), self.payload(reference="BIG", amount="95000", timestamp="2026-11-20T02:30:00+03:00", counterparty="Stranger"), format="json").data
        self.assertIn(big["risk_level"], ("suspicious", "high_risk"))
        self.assertTrue(big["alert_id"] is not None or FraudAlert.objects.filter(transaction_id=big["id"]).exists())
        r = self.c.patch(reverse("api-transaction-detail", args=[big["id"]]), {"amount": "1000", "timestamp": "2026-11-20T10:15:00+03:00", "counterparty": "Shop"}, format="json")
        self.assertEqual((r.status_code, r.data["risk_level"]), (200, "normal"))
        self.assertEqual(FraudAlert.objects.get(transaction_id=big["id"]).resolution, "auto_cleared")
        self.assertEqual(self.c.delete(reverse("api-transaction-detail", args=[big["id"]])).status_code, 204)
        self.assertFalse(Transaction.objects.filter(pk=big["id"]).exists())
        self.assertEqual({"transaction_update", "transaction_delete"} - set(AuditLog.objects.values_list("action", flat=True)), set())

    def test_search_filter_sort_pagination(self):
        for k in range(30):
            self.c.post(reverse("api-transactions"), self.payload(reference=f"R{k:02d}", amount=str(100 + k), counterparty="Alpha" if k % 2 else "Beta", channel="card" if k % 3 == 0 else "ussd",
                                                                  timestamp=f"2026-11-{k + 1:02d}T10:00:00+03:00"), format="json")
        g = lambda q="": self.c.get(reverse("api-transactions") + "?" + q).data
        self.assertEqual((g()["count"], len(g()["results"]), g("page=2")["results"][0]["reference"] != g()["results"][0]["reference"]), (30, 25, True))
        self.assertEqual(g("page_size=10")["count"], 30); self.assertEqual(len(g("page_size=10")["results"]), 10)
        self.assertEqual(g("q=alpha")["count"], 15)
        self.assertEqual(g("channel=card")["count"], 10)
        self.assertEqual([r["reference"] for r in g("ordering=amount")["results"][:2]], ["R00", "R01"])
        self.assertEqual(g("ordering=-amount")["results"][0]["reference"], "R29")
        self.assertEqual(g("min_amount=125&max_amount=127")["count"], 3)
        self.assertEqual(g("date_from=2026-11-10&date_to=2026-11-12")["count"], 3)
        self.assertEqual(g("ordering=__import__")["count"], 30)       # unknown sort ignored, not an error
        self.assertEqual(g("risk_level=high_risk")["count"], 0)

    def test_export_csv_respects_filters(self):
        for k in range(4):
            self.c.post(reverse("api-transactions"), self.payload(reference=f"E{k}", counterparty="Alpha" if k < 2 else "=cmd|' /C calc'!A0"), format="json")
        r = self.c.get(reverse("api-transactions-export") + "?q=Alpha")
        rows = list(csv.reader(io.StringIO(r.content.decode())))
        self.assertEqual((r["Content-Type"], len(rows)), ("text/csv; charset=utf-8", 3))
        allrows = self.c.get(reverse("api-transactions-export")).content.decode()
        self.assertIn("'=cmd", allrows)

    def test_detection_settings(self):
        r = self.c.get(reverse("api-detection-settings"))
        self.assertEqual(r.data["defaults"]["suspicious_at"], 30)
        self.assertEqual(self.c.put(reverse("api-detection-settings"), {"suspicious_at": 70, "high_risk_at": 60}, format="json").status_code, 400)
        self.assertEqual(self.c.put(reverse("api-detection-settings"), {"bogus": 1}, format="json").status_code, 400)
        self.assertEqual(self.c.put(reverse("api-detection-settings"), {"z_threshold": "x"}, format="json").status_code, 400)
        ok = self.c.put(reverse("api-detection-settings"), {"suspicious_at": 40}, format="json")
        self.assertEqual((ok.status_code, ok.data["current"]["suspicious_at"]), (200, 40))
        self.assertEqual(self.c.get(reverse("api-detection-settings")).data["current"]["suspicious_at"], 40)
        self.assertEqual(api(self.fin2).get(reverse("api-detection-settings")).data["current"]["suspicious_at"], 30)   # per user
        self.assertTrue(AuditLog.objects.filter(action="detection_settings").exists())


class EndToEndFraudWorkflowTests(IsolatedMedia, TestCase):
    """Upload -> preview -> validate -> import -> detect -> alerts -> dashboard numbers -> explanation -> export."""

    def setUp(self):
        super().setUp()
        self.fin = mkuser("fin", roles.FINANCE); self.c = api(self.fin)

    def run_flow(self, filename, data, ctype):
        r = self.c.post(reverse("api-imports"), {"file": SimpleUploadedFile(filename, data, content_type=ctype)}, format="multipart")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(r.data["preview"]), 10)
        self.assertEqual(r.data["guessed_mapping"]["reference"], "Receipt No")
        self.assertEqual({"reference", "account_id", "amount", "timestamp"}, {f["key"] for f in r.data["fields"] if f["required"]})
        bid = r.data["batch"]["id"]
        self.assertEqual(Transaction.objects.count(), 0)                        # nothing imported before the user confirms
        early = self.c.post(reverse("api-import-confirm", args=[bid]))
        self.assertEqual(early.status_code, 400)                                  # cannot skip the checking step
        v = self.c.post(reverse("api-import-validate", args=[bid]), {"mapping": r.data["guessed_mapping"], "defaults": {"currency": "KES"}}, format="json")
        self.assertEqual(v.status_code, 200, v.data)
        self.assertEqual((v.data["summary"]["total"], v.data["summary"]["valid"], v.data["summary"]["rejected"], v.data["problems_total"]), (306, 300, 6, 6))
        self.assertEqual(Transaction.objects.count(), 0)                        # still nothing imported
        done = self.c.post(reverse("api-import-confirm", args=[bid]))
        self.assertEqual(done.status_code, 200, done.data)
        return done.data

    def check_results(self, done):
        self.assertEqual((done["batch"]["status"], done["batch"]["imported_rows"], done["batch"]["rejected_rows"]), ("completed", 300, 6))
        self.assertGreater(done["batch"]["flagged_rows"], 0)
        listing = self.c.get(reverse("api-transactions") + "?risk_level=high_risk&ordering=-risk_score").data
        self.assertGreater(listing["count"], 0)
        top = listing["results"][0]
        detail = self.c.get(reverse("api-transaction-detail", args=[top["id"]])).data
        self.assertTrue(detail["explanations"]); self.assertEqual(detail["risk_score"], sum(e["points"] for e in detail["explanations"]) if detail["risk_score"] < 100 else 100)
        self.assertIn("High risk", detail["summary"]); self.assertTrue(detail["recommended_action"])
        refs = set(Transaction.objects.exclude(risk_level="normal").values_list("reference", flat=True))
        self.assertTrue({"SYN-ANOM-LARGE", "SYN-ANOM-ABSOLUTE"} <= refs)
        self.assertEqual(Transaction.objects.exclude(reference__startswith="SYN-ANOM").exclude(risk_level="normal").count(), len(refs - set(Transaction.objects.filter(reference__startswith="SYN-ANOM").values_list("reference", flat=True))))
        alerts = self.c.get(reverse("api-alerts")).data
        self.assertEqual(alerts["count"], FraudAlert.objects.count())
        self.assertEqual(alerts["count"], Transaction.objects.exclude(risk_level="normal").count())
        a = alerts["results"][0]
        ad = self.c.get(reverse("api-alert-detail", args=[a["id"]])).data
        self.assertTrue(ad["transaction"]["explanations"]); self.assertEqual(ad["events"][-1]["kind"], "created")
        s = self.c.get(reverse("api-transactions-analytics")).data
        self.assertEqual((s["total"], s["high_risk"] + s["suspicious"] + s["normal"]), (300, 300))
        self.assertEqual(s["suspicious"] + s["high_risk"], alerts["count"])
        self.assertEqual(s["alerts"]["open"], alerts["count"])
        self.assertEqual(self.c.get(reverse("api-transactions-report")).content[:4], b"%PDF")
        self.assertEqual(len(list(csv.reader(io.StringIO(self.c.get(reverse("api-transactions-export")).content.decode())))), 301)
        self.assertEqual(list(importer.import_dir().glob("*")), [])              # temporary upload removed
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"import_upload", "import_complete", "report_export", "transactions_export"} <= actions)

    def test_csv_workflow(self):
        self.check_results(self.run_flow("synthetic_transactions.csv", (SAMPLE / "synthetic_transactions.csv").read_bytes(), "text/csv"))

    def test_xlsx_workflow(self):
        self.check_results(self.run_flow("synthetic_transactions.xlsx", (SAMPLE / "synthetic_transactions.xlsx").read_bytes(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))

    def test_xlsx_and_csv_give_identical_results(self):
        self.run_flow("a.csv", (SAMPLE / "synthetic_transactions.csv").read_bytes(), "text/csv")
        snap = {t.reference: (t.risk_score, t.risk_level) for t in Transaction.objects.all()}
        Transaction.objects.all().delete(); ImportBatch.objects.all().delete()
        self.run_flow("a.xlsx", (SAMPLE / "synthetic_transactions.xlsx").read_bytes(), "application/octet-stream")
        self.assertEqual(snap, {t.reference: (t.risk_score, t.risk_level) for t in Transaction.objects.all()})

    def test_cancel_removes_upload_and_imports_nothing(self):
        r = self.c.post(reverse("api-imports"), {"file": SimpleUploadedFile("a.csv", (SAMPLE / "synthetic_transactions.csv").read_bytes())}, format="multipart")
        bid = r.data["batch"]["id"]
        self.assertEqual(len(list(importer.import_dir().glob("*"))), 1)
        self.assertEqual(self.c.post(reverse("api-import-cancel", args=[bid])).data["status"], "cancelled")
        self.assertEqual((len(list(importer.import_dir().glob("*"))), Transaction.objects.count()), (0, 0))
        self.assertEqual(self.c.post(reverse("api-import-validate", args=[bid]), {"mapping": {}}, format="json").status_code, 404)

    def test_import_endpoints_require_permission_and_ownership(self):
        data = (SAMPLE / "synthetic_transactions.csv").read_bytes()
        self.assertEqual(api(mkuser("s2")).post(reverse("api-imports"), {"file": SimpleUploadedFile("a.csv", data)}, format="multipart").status_code, 403)
        r = self.c.post(reverse("api-imports"), {"file": SimpleUploadedFile("a.csv", data)}, format="multipart")
        bid = r.data["batch"]["id"]; other = api(mkuser("fin2", roles.FINANCE))
        for name in ("api-import-validate", "api-import-confirm", "api-import-cancel"):
            self.assertEqual(other.post(reverse(name, args=[bid]), {}, format="json").status_code, 404, name)
        self.assertEqual(other.get(reverse("api-import-detail", args=[bid])).status_code, 404)

    def test_bad_uploads_via_api(self):
        for name, data in [("x.exe", b"MZ"), ("e.csv", b"")]:
            r = self.c.post(reverse("api-imports"), {"file": SimpleUploadedFile(name, data)}, format="multipart")
            self.assertEqual(r.status_code, 400); self.assertIn("file", r.data)
        self.assertEqual(self.c.post(reverse("api-imports"), {}, format="multipart").status_code, 400)
        self.assertEqual(ImportBatch.objects.count(), 0)

    def test_same_file_twice_warns_and_does_not_duplicate(self):
        data = (SAMPLE / "synthetic_transactions.csv").read_bytes()
        self.run_flow("a.csv", data, "text/csv")
        r = self.c.post(reverse("api-imports"), {"file": SimpleUploadedFile("again.csv", data)}, format="multipart")
        self.assertTrue(r.data["same_file_before"]); self.assertIn("already imported", r.data["same_file_note"])
        bid = r.data["batch"]["id"]
        v = self.c.post(reverse("api-import-validate", args=[bid]), {"mapping": r.data["guessed_mapping"], "defaults": {}}, format="json")
        self.assertEqual((v.data["summary"]["valid"], v.data["summary"]["already_imported"]), (0, 300))
        self.c.post(reverse("api-import-confirm", args=[bid]))
        self.assertEqual(Transaction.objects.count(), 300)


class AlertWorkflowTests(TestCase):
    def setUp(self):
        self.fin = mkuser("fin", roles.FINANCE)
        for r in history():
            Transaction.objects.create(owner=self.fin, reference=f"H{r['id']}", account_id="A1", amount=Decimal(str(r["amount"])), timestamp=r["timestamp"].to_pydatetime(), counterparty="Shop", location="Nairobi")
        self.big = Transaction.objects.create(owner=self.fin, reference="BIG", account_id="A1", amount=Decimal("90000"), timestamp=T(20, 2, 30).to_pydatetime(), counterparty="New", location="Mombasa")
        analyse_owner(self.fin); self.alert = FraudAlert.objects.get(); self.c = api(self.fin)

    def act(self, **body):
        return self.c.post(reverse("api-alert-detail", args=[self.alert.pk]), body, format="json")

    def test_acknowledge_resolve_reopen_note_with_history(self):
        self.assertEqual(self.act(action="acknowledge").data["status"], "acknowledged")
        self.assertEqual(self.act(action="resolve").status_code, 400)               # must say how it was resolved
        r = self.act(action="resolve", resolution="not_fraud", note="Customer confirmed by phone")
        self.assertEqual((r.data["status"], r.data["resolution"]), ("resolved", "not_fraud"))
        self.assertIsNotNone(r.data["resolved_at"])
        self.assertEqual(self.act(action="reopen").data["status"], "open")
        self.assertEqual(self.act(action="note").status_code, 400)
        n = self.act(action="note", note="Escalated to branch manager")
        kinds = [e["kind"] for e in n.data["events"]]
        self.assertEqual(kinds[:1], ["note"]); self.assertIn("acknowledge", kinds); self.assertIn("resolve", kinds)
        self.assertTrue(any("Customer confirmed by phone" in e["message"] for e in n.data["events"]))
        self.assertEqual(self.act(action="resolve", resolution="confirmed_fraud").data["resolution_label"], "Confirmed as fraud")   # only a human can confirm
        self.assertEqual({"alert_acknowledge", "alert_resolve", "alert_reopen", "alert_note"} - set(AuditLog.objects.values_list("action", flat=True)), set())

    def test_nothing_is_auto_labelled_fraud(self):
        self.assertEqual(FraudAlert.objects.get().resolution, "")
        self.assertNotIn("confirmed_fraud", [a.resolution for a in FraudAlert.objects.all()])

    def test_invalid_action_and_resolution(self):
        self.assertEqual(self.act(action="delete").status_code, 400)
        self.assertEqual(self.act(action="resolve", resolution="auto_cleared").status_code, 400)

    def test_list_filters(self):
        g = lambda q: self.c.get(reverse("api-alerts") + "?" + q).data["count"]
        self.assertEqual((g("status=open"), g("status=resolved"), g("q=BIG"), g("q=zzz"), g("severity=" + self.alert.severity)), (1, 0, 1, 0, 1))

    def test_alert_actions_need_manage_permission_and_ownership(self):
        adm = api(mkuser("adm", roles.ADMIN))
        self.assertEqual(adm.get(reverse("api-alert-detail", args=[self.alert.pk])).status_code, 200)        # can view
        self.assertEqual(adm.post(reverse("api-alert-detail", args=[self.alert.pk]), {"action": "acknowledge"}, format="json").status_code, 404)   # but not act on others'
        self.assertEqual(api(mkuser("std2")).post(reverse("api-alert-detail", args=[self.alert.pk]), {"action": "acknowledge"}, format="json").status_code, 403)
        self.assertEqual(api(mkuser("fin2", roles.FINANCE)).get(reverse("api-alert-detail", args=[self.alert.pk])).status_code, 404)
