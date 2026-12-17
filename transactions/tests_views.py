"""Smoke and workflow tests for the server-rendered fraud pages (the browser-facing screens)."""
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts import roles
from accounts.models import AuditLog

from .models import FraudAlert, ImportBatch, Transaction

User = get_user_model()
PW = "Str0ng-Passw0rd!x"
SAMPLE = Path(settings.BASE_DIR) / "sample_data" / "synthetic_transactions.csv"


def login(name, role):
    u = User.objects.create_user(name, f"{name}@example.com", PW)
    roles.set_role(u, role)
    c = Client(); assert c.login(username=name, password=PW)
    return u, c


class FraudPagesTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        ov = override_settings(MEDIA_ROOT=self.tmp); ov.enable()
        self.addCleanup(ov.disable); self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fin, self.c = login("fin", roles.FINANCE)

    def run_import(self):
        r = self.c.post(reverse("import_start"), {"file": SimpleUploadedFile("s.csv", SAMPLE.read_bytes())})
        batch = ImportBatch.objects.get()
        self.assertRedirects(r, reverse("import_map", args=[batch.pk]))
        page = self.c.get(reverse("import_map", args=[batch.pk]))
        self.assertContains(page, "Match the columns")
        m = batch.column_mapping
        post = {f"map_{k}": v for k, v in m.items() if v}; post["currency"] = "KES"
        self.assertRedirects(self.c.post(reverse("import_map", args=[batch.pk]), post), reverse("import_review", args=[batch.pk]))
        review = self.c.get(reverse("import_review", args=[batch.pk]))
        self.assertContains(review, "Ready to import"); self.assertContains(review, "Missing transaction reference")
        self.assertEqual(Transaction.objects.count(), 0)                       # nothing imported until confirmed
        self.assertRedirects(self.c.post(reverse("import_confirm", args=[batch.pk])), reverse("import_detail", args=[batch.pk]))
        return batch

    def test_full_import_wizard_then_every_page_renders(self):
        batch = self.run_import()
        self.assertEqual(Transaction.objects.count(), 300)
        self.assertGreater(FraudAlert.objects.count(), 0)
        t = Transaction.objects.filter(risk_level="high_risk").first() or Transaction.objects.exclude(risk_level="normal").first()
        a = FraudAlert.objects.first()
        for name, args in [("tx_list", []), ("tx_create", []), ("tx_detail", [t.pk]), ("tx_edit", [t.pk]), ("import_start", []), ("import_history", []), ("import_detail", [batch.pk]),
                           ("alert_list", []), ("alert_detail", [a.pk]), ("fraud_analytics", []), ("detection_settings", []), ("dashboard", []), ("check_hub", [])]:
            r = self.c.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 200, name)
        self.assertContains(self.c.get(reverse("tx_detail", args=[t.pk])), "Why was it rated this way?")
        self.assertContains(self.c.get(reverse("fraud_analytics")), "chart-data")
        self.assertContains(self.c.get(reverse("dashboard")), "Financial fraud overview")
        self.assertEqual(self.c.get(reverse("fraud_report"))["Content-Type"], "application/pdf")
        self.assertEqual(self.c.get(reverse("tx_export") + "?risk_level=high_risk")["Content-Type"], "text/csv; charset=utf-8")

    def test_list_filters_sorting_and_pagination(self):
        self.run_import()
        r = self.c.get(reverse("tx_list") + "?risk_level=high_risk&ordering=-risk_score")
        self.assertTrue(all(t.risk_level == "high_risk" for t in r.context["page_obj"]))
        self.assertEqual(self.c.get(reverse("tx_list"))["Content-Type"].split(";")[0], "text/html")
        self.assertEqual(len(self.c.get(reverse("tx_list")).context["page_obj"]), 20)
        self.assertEqual(self.c.get(reverse("tx_list") + "?page=2").context["page_obj"].number, 2)
        self.assertEqual(self.c.get(reverse("tx_list") + "?min_amount=zzz&ordering=__x").status_code, 200)
        self.assertContains(self.c.get(reverse("tx_list") + "?q=nothing-matches-this"), "No transactions match")

    def test_create_edit_delete_through_the_forms(self):
        data = {"reference": "WEB-1", "account_id": "A1", "amount": "1500.00", "currency": "kes", "tx_type": "payment", "timestamp": "2026-11-05T10:15",
                "status": "completed", "counterparty": "Shop", "location": "Nairobi", "channel": "mobile_money"}
        r = self.c.post(reverse("tx_create"), data)
        t = Transaction.objects.get(reference="WEB-1")
        self.assertRedirects(r, reverse("tx_detail", args=[t.pk]))
        self.assertEqual((t.currency, t.source, t.analysed_at is not None), ("KES", "manual", True))
        bad = self.c.post(reverse("tx_create"), {**data, "amount": "-1", "currency": "KENYA", "timestamp": "2099-01-01T00:00"})
        self.assertContains(bad, "invalid-feedback"); self.assertEqual(Transaction.objects.count(), 1)
        self.assertContains(self.c.post(reverse("tx_create"), data), "already have a transaction")
        self.c.post(reverse("tx_edit", args=[t.pk]), {**data, "amount": "99.00"})
        t.refresh_from_db(); self.assertEqual(str(t.amount), "99.00")
        self.assertEqual(self.c.get(reverse("tx_delete", args=[t.pk])).status_code, 405)
        self.c.post(reverse("tx_delete", args=[t.pk]))
        self.assertEqual(Transaction.objects.count(), 0)
        self.assertTrue({"transaction_create", "transaction_update", "transaction_delete"} <= set(AuditLog.objects.values_list("action", flat=True)))

    def test_alert_actions_through_the_page(self):
        self.run_import()
        a = FraudAlert.objects.first()
        self.c.post(reverse("alert_action", args=[a.pk]), {"action": "acknowledge"})
        self.c.post(reverse("alert_action", args=[a.pk]), {"action": "resolve"})                                  # no resolution: refused
        a.refresh_from_db(); self.assertEqual(a.status, "acknowledged")
        self.c.post(reverse("alert_action", args=[a.pk]), {"action": "resolve", "resolution": "not_fraud", "note": "Confirmed by phone"})
        a.refresh_from_db(); self.assertEqual((a.status, a.resolution), ("resolved", "not_fraud"))
        self.assertContains(self.c.get(reverse("alert_detail", args=[a.pk])), "Confirmed by phone")
        self.assertEqual(self.c.get(reverse("alert_list") + "?status=resolved").context["page_obj"].paginator.count, 1)

    def test_detection_settings_form_and_reset(self):
        self.run_import()
        before = Transaction.objects.exclude(risk_level="normal").count()
        page = self.c.get(reverse("detection_settings"))
        initial = {n: f.value() for n, f in page.context["form"].fields.items() and ((k, page.context["form"][k]) for k in page.context["form"].fields)}
        bad = self.c.post(reverse("detection_settings"), {**initial, "suspicious_at": 90, "high_risk_at": 80})
        self.assertContains(bad, "must be higher")
        self.c.post(reverse("detection_settings"), {**initial, "suspicious_at": 95, "high_risk_at": 99})
        self.assertLess(Transaction.objects.exclude(risk_level="normal").count(), before)
        self.c.post(reverse("detection_settings"), {"reset": "1"})
        self.assertEqual(Transaction.objects.exclude(risk_level="normal").count(), before)

    def test_cancel_deletes_temp_file(self):
        self.c.post(reverse("import_start"), {"file": SimpleUploadedFile("s.csv", SAMPLE.read_bytes())})
        b = ImportBatch.objects.get()
        self.assertTrue(any(Path(self.tmp).rglob("*.csv")))
        self.c.post(reverse("import_cancel", args=[b.pk]))
        self.assertFalse(any(Path(self.tmp).rglob("*.csv")))
        b.refresh_from_db(); self.assertEqual(b.status, "cancelled")

    def test_bad_upload_shows_error(self):
        r = self.c.post(reverse("import_start"), {"file": SimpleUploadedFile("x.exe", b"MZ")})
        self.assertContains(r, "data-file-error"); self.assertContains(r, "Only CSV and XLSX")

    def test_user_isolation_on_pages(self):
        self.run_import()
        _, other = login("fin2", roles.FINANCE)
        t = Transaction.objects.first(); a = FraudAlert.objects.first()
        for name, args in [("tx_detail", [t.pk]), ("tx_edit", [t.pk]), ("alert_detail", [a.pk])]:
            self.assertEqual(other.get(reverse(name, args=args)).status_code, 404, name)
        self.assertEqual(other.post(reverse("tx_delete", args=[t.pk])).status_code, 404)
        self.assertEqual(other.post(reverse("alert_action", args=[a.pk]), {"action": "acknowledge"}).status_code, 404)
        self.assertEqual(other.get(reverse("tx_list")).context["counts"]["total"], 0)


class FraudAccessTests(TestCase):
    NAMES = ["tx_list", "tx_create", "import_start", "import_history", "alert_list", "fraud_analytics", "detection_settings", "fraud_report", "tx_export"]

    def test_standard_and_security_users_are_blocked_with_friendly_page(self):
        for role in (roles.STANDARD, roles.SECURITY):
            _, c = login(f"u_{role[:3]}", role)
            for n in self.NAMES:
                r = c.get(reverse(n))
                self.assertEqual(r.status_code, 403, f"{role} {n}")
            self.assertContains(c.get(reverse("tx_list")), "not part of your role", status_code=403)
            self.assertNotContains(c.get(reverse("dashboard")), "Financial fraud overview")
            self.assertNotContains(c.get(reverse("dashboard")), "Fraud alerts")

    def test_anonymous_goes_to_login(self):
        for n in self.NAMES:
            r = Client().get(reverse(n))
            self.assertEqual(r.status_code, 302, n); self.assertIn("/accounts/login/", r["Location"])

    def test_admin_sees_everything_but_only_edits_own(self):
        fin, fc = login("finx", roles.FINANCE)
        Transaction.objects.create(owner=fin, reference="X1", account_id="A", amount=5, timestamp="2026-11-01T10:00:00+03:00")
        _, ac = login("admx", roles.ADMIN)
        t = Transaction.objects.get()
        self.assertEqual(ac.get(reverse("tx_detail", args=[t.pk])).status_code, 200)
        self.assertEqual(ac.get(reverse("tx_edit", args=[t.pk])).status_code, 404)
        self.assertEqual(ac.post(reverse("tx_delete", args=[t.pk])).status_code, 404)
        self.assertContains(ac.get(reverse("tx_list")), "X1")

    def test_finance_sidebar_has_fraud_section_and_standard_does_not(self):
        _, fc = login("f9", roles.FINANCE); _, sc = login("s9", roles.STANDARD)
        self.assertContains(fc.get(reverse("dashboard")), "Fraud alerts")
        self.assertNotContains(sc.get(reverse("dashboard")), "Import transactions")


class OnboardingUITests(TestCase):
    def test_welcome_modal_checklist_and_dismissal(self):
        u, c = login("newbie", roles.STANDARD)
        page = c.get(reverse("dashboard"))
        self.assertContains(page, "welcomeModal"); self.assertContains(page, "Getting started")
        c.post(reverse("onboarding_update"), {"what": "welcome"}); c.post(reverse("onboarding_update"), {"what": "checklist"})
        page = c.get(reverse("dashboard"))
        self.assertNotContains(page, "welcomeModal"); self.assertNotContains(page, "Getting started")

    def test_checklist_ticks_follow_real_activity(self):
        u, c = login("doer", roles.STANDARD)
        c.post(reverse("scan"), {"url": "https://example.com"})
        steps = c.get(reverse("dashboard")).context["checklist"]
        self.assertEqual([s["done"] for s in steps], [True, False, False])
