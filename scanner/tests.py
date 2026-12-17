from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from .services import analyze_url, analyze_message, analyze_document
from .models import Scan

class URLAnalysisTests(TestCase):
    def test_http_url_gets_warning(self):
        result=analyze_url("http://example.com")
        self.assertIn("does not use HTTPS"," ".join(result["findings"]))
    def test_shortened_sensitive_url_is_flagged(self):
        self.assertEqual(analyze_url("http://bit.ly/login")["verdict"],"suspicious")

class MessageAnalysisTests(TestCase):
    def test_otp_urgent_message_is_flagged(self):
        result=analyze_message("URGENT verify now and send your OTP password immediately")
        self.assertEqual(result["verdict"],"suspicious")
        self.assertGreaterEqual(result["score"],25)
    def test_benign_message_is_inconclusive_not_safe(self):
        self.assertEqual(analyze_message("Hello, are we still meeting tomorrow?")["verdict"],"inconclusive")

class DocumentAnalysisTests(TestCase):
    def test_rejects_unsupported_extension(self):
        f=SimpleUploadedFile("payload.exe",b"MZfake")
        with self.assertRaises(ValueError): analyze_document(f)
    def test_rejects_extension_signature_mismatch(self):
        f=SimpleUploadedFile("not-a-pdf.pdf",b"not really a pdf")
        with self.assertRaises(ValueError): analyze_document(f)

class ScanAccessTests(TestCase):
    def test_user_sees_only_own_scans(self):
        get_user_model().objects.create_user(username="alice",password="StrongPass123!")
        other=get_user_model().objects.create_user(username="bob",password="StrongPass123!")
        Scan.objects.create(user=other,submitted_url="https://example.com",normalized_host="example.com",verdict="safe")
        self.client.login(username="alice",password="StrongPass123!")
        response=self.client.get("/scanner/history/")
        self.assertNotContains(response,"example.com")


# ======================================================================
# Extended tests: views, forms, uploads, incidents, API, reports, security
# ======================================================================
import csv
import io

from django.core import mail
from django.test import override_settings
from unittest import mock
from django.urls import reverse
from rest_framework.test import APIClient

from .models import DocumentAnalysis, Incident, MessageAnalysis, risk_level_for
from .services import highlight_message, message_indicator_groups

User = get_user_model()
PW = "Str0ng-Passw0rd!x"


def make_user(name="alice", email=None):
    return User.objects.create_user(username=name, password=PW, email=email or f"{name}@example.com")


class LoggedInCase(TestCase):
    def setUp(self):
        self.user = make_user()
        self.client.login(username="alice", password=PW)


class ServiceAccuracyTests(TestCase):
    def test_pin_inside_longer_words_is_not_flagged(self):
        r = analyze_message("Thanks for shopping with us, we are spinning up the hotpot tonight")
        self.assertEqual(r["score"], 0)
        self.assertEqual(r["verdict"], "inconclusive")

    def test_whole_word_pin_is_flagged(self):
        self.assertGreater(analyze_message("please send your PIN today")["score"], 0)

    def test_highlight_escapes_html(self):
        out = str(highlight_message("<script>alert(1)</script> act now"))
        self.assertNotIn("<script>", out)
        self.assertIn("&lt;script&gt;", out)
        self.assertIn('class="hl hl-urgency"', out)

    def test_indicator_groups(self):
        groups = {g["key"] for g in message_indicator_groups("Act now, send your PIN at http://x.example")}
        self.assertEqual(groups, {"urgency", "credentials", "links"})

    def test_risk_levels_never_say_safe(self):
        self.assertEqual(risk_level_for(0, "safe"), "none")
        self.assertEqual(risk_level_for(10, "safe"), "low")
        self.assertEqual(risk_level_for(30, "suspicious"), "medium")
        self.assertEqual(risk_level_for(70, "suspicious"), "high")
        self.assertEqual(risk_level_for(100, "malicious"), "critical")


class PublicAndAuthTests(TestCase):
    def test_public_pages_render(self):
        for name, args in [("home", []), ("login", []), ("register", []), ("password_reset", []), ("education", []),
                           ("education_article", ["spot-phishing"])]:
            r = self.client.get(reverse(name, args=args))
            self.assertEqual(r.status_code, 200, name)

    def test_home_sample_is_engine_generated_and_labelled(self):
        r = self.client.get(reverse("home"))
        self.assertContains(r, "Example only")
        self.assertContains(r, "does not use HTTPS")

    def test_protected_pages_redirect_anonymous(self):
        for name in ["dashboard", "scan", "scan_history", "message_scan", "document_scan", "incidents", "incident_create",
                     "reports", "profile", "account_settings"]:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn("/accounts/login/", r["Location"])

    def test_unknown_article_and_page_give_404_page(self):
        self.assertEqual(self.client.get(reverse("education_article", args=["nope"])).status_code, 404)
        r = self.client.get("/definitely/missing/")
        self.assertEqual(r.status_code, 404)
        self.assertContains(r, "could not find that page", status_code=404)

    def test_register_logs_in_and_stores_user(self):
        r = self.client.post(reverse("register"), {"username": "newbie", "email": "n@example.com", "password1": PW, "password2": PW})
        self.assertRedirects(r, reverse("dashboard"))
        self.assertTrue(User.objects.filter(username="newbie", email="n@example.com").exists())
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200)

    def test_register_rejects_duplicate_email_and_weak_password(self):
        make_user("bob", "bob@example.com")
        r = self.client.post(reverse("register"), {"username": "x", "email": "BOB@example.com", "password1": PW, "password2": PW})
        self.assertContains(r, "already exists")
        r = self.client.post(reverse("register"), {"username": "y", "email": "y@example.com", "password1": "12345678", "password2": "12345678"})
        self.assertEqual(User.objects.filter(username="y").count(), 0)
        self.assertContains(r, "invalid-feedback")

    def test_login_logout_flow(self):
        make_user("carol")
        r = self.client.post(reverse("login"), {"username": "carol", "password": "wrong"})
        self.assertContains(r, "Please enter a correct")
        r = self.client.post(reverse("login"), {"username": "carol", "password": PW})
        self.assertRedirects(r, reverse("dashboard"))
        r = self.client.post(reverse("logout"))
        self.assertRedirects(r, reverse("home"))
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_password_reset_end_to_end(self):
        make_user("dave", "dave@example.com")
        r = self.client.post(reverse("password_reset"), {"email": "dave@example.com"})
        self.assertRedirects(r, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Reset your SalamaNet AI password", mail.outbox[0].subject)
        link = [w for w in mail.outbox[0].body.split() if "/reset/" in w][0]
        path = "/" + link.split("://", 1)[1].split("/", 1)[1]
        r = self.client.get(path, follow=True)
        self.assertContains(r, "Choose a new password")
        post_url = r.redirect_chain[-1][0]
        r = self.client.post(post_url, {"new_password1": "An0ther-Str0ng-Pw!", "new_password2": "An0ther-Str0ng-Pw!"})
        self.assertRedirects(r, reverse("password_reset_complete"))
        self.assertTrue(self.client.login(username="dave", password="An0ther-Str0ng-Pw!"))

    def test_password_reset_does_not_reveal_unknown_email(self):
        r = self.client.post(reverse("password_reset"), {"email": "ghost@example.com"})
        self.assertRedirects(r, reverse("password_reset_done"))

    def test_password_reset_bad_link_shows_friendly_error(self):
        r = self.client.get("/accounts/reset/bad/token/")
        self.assertContains(r, "no longer works")


class ProfileSettingsTests(LoggedInCase):
    def test_profile_update_saves(self):
        r = self.client.post(reverse("profile"), {"first_name": "Alice", "last_name": "W", "email": "new@example.com"})
        self.assertRedirects(r, reverse("profile"))
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.email), ("Alice", "new@example.com"))

    def test_profile_rejects_email_used_by_someone_else(self):
        make_user("zed", "zed@example.com")
        r = self.client.post(reverse("profile"), {"first_name": "", "last_name": "", "email": "zed@example.com"})
        self.assertContains(r, "Another account")

    def test_password_change(self):
        self.assertEqual(self.client.get(reverse("password_change")).status_code, 200)
        r = self.client.post(reverse("password_change"), {"old_password": PW, "new_password1": "Br4nd-New-Pass!!", "new_password2": "Br4nd-New-Pass!!"})
        self.assertRedirects(r, reverse("password_change_done"))
        self.assertEqual(self.client.get(reverse("password_change_done")).status_code, 200)

    def test_delete_account_requires_correct_password_and_cascades(self):
        Scan.objects.create(user=self.user, submitted_url="https://a.example", normalized_host="a.example", verdict="safe")
        self.client.post(reverse("delete_account"), {"password": "nope"})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
        self.client.post(reverse("delete_account"), {"password": PW})
        self.assertFalse(User.objects.filter(username="alice").exists())
        self.assertEqual(Scan.objects.count(), 0)

    def test_delete_account_is_post_only(self):
        self.assertEqual(self.client.get(reverse("delete_account")).status_code, 405)


class URLScannerViewTests(LoggedInCase):
    def test_page_renders_and_prefills_from_query(self):
        r = self.client.get(reverse("scan") + "?url=https://example.com/a")
        self.assertContains(r, 'value="https://example.com/a"')

    def test_submit_stores_scan_and_redirects_to_detail(self):
        r = self.client.post(reverse("scan"), {"url": "http://bit.ly/login"})
        scan = Scan.objects.get(user=self.user)
        self.assertRedirects(r, reverse("scan_detail", args=[scan.pk]))
        self.assertEqual(scan.verdict, "suspicious")
        page = self.client.get(reverse("scan_detail", args=[scan.pk]))
        self.assertContains(page, "bit.ly")
        self.assertContains(page, "Download PDF report")

    def test_clean_result_never_claims_safe(self):
        self.client.post(reverse("scan"), {"url": "https://example.com"})
        scan = Scan.objects.get(user=self.user)
        page = self.client.get(reverse("scan_detail", args=[scan.pk])).content.decode()
        self.assertIn("No indicators found", page)
        self.assertNotRegex(page, r"(?i)\b(this (site|link) is safe|is safe to)\b")

    def test_bare_domain_assumes_https_not_http(self):
        self.client.post(reverse("scan"), {"url": "example.com"})
        self.assertEqual(Scan.objects.get(user=self.user).submitted_url, "https://example.com")

    def test_invalid_url_is_rejected_with_message(self):
        r = self.client.post(reverse("scan"), {"url": "javascript:alert(1)"})
        self.assertEqual(Scan.objects.count(), 0)
        self.assertContains(r, "invalid-feedback")

    def test_flagged_scan_opens_one_incident_linked_to_source(self):
        self.client.post(reverse("scan"), {"url": "http://bit.ly/login"})
        inc = Incident.objects.get(user=self.user)
        self.assertEqual((inc.source_kind, inc.source_id), ("url", Scan.objects.get().pk))
        self.assertEqual(inc.events.count(), 1)

    def test_other_users_scan_is_404(self):
        other = make_user("mallory")
        s = Scan.objects.create(user=other, submitted_url="https://x.example", normalized_host="x.example", verdict="safe")
        self.assertEqual(self.client.get(reverse("scan_detail", args=[s.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("report_download", args=["url", s.pk])).status_code, 404)


class MessageScannerViewTests(LoggedInCase):
    SCAM = "URGENT: verify now and send your PIN or OTP to claim your prize http://mpesa-verify.example/x"

    def test_all_message_types_accepted(self):
        for t in ["sms", "whatsapp", "email", "social"]:
            r = self.client.post(reverse("message_scan"), {"message_type": t, "subject": "", "content": self.SCAM})
            self.assertEqual(r.status_code, 302, t)
        self.assertEqual(MessageAnalysis.objects.filter(user=self.user).count(), 4)

    def test_result_page_highlights_and_recommends(self):
        self.client.post(reverse("message_scan"), {"message_type": "sms", "subject": "", "content": self.SCAM})
        obj = MessageAnalysis.objects.get()
        page = self.client.get(reverse("message_detail", args=[obj.pk]))
        self.assertContains(page, "hl-urgency")
        self.assertContains(page, "hl-credentials")
        self.assertContains(page, "Never share an OTP")
        self.assertEqual(obj.verdict, "suspicious")

    def test_benign_message_is_inconclusive_with_honest_wording(self):
        self.client.post(reverse("message_scan"), {"message_type": "sms", "subject": "", "content": "See you at lunch tomorrow, bring the notes."})
        obj = MessageAnalysis.objects.get()
        self.assertEqual(obj.verdict, "inconclusive")
        page = self.client.get(reverse("message_detail", args=[obj.pk])).content.decode()
        self.assertIn("does not mean the message is genuine", page)
        self.assertEqual(Incident.objects.count(), 0)

    def test_too_short_message_rejected(self):
        r = self.client.post(reverse("message_scan"), {"message_type": "sms", "subject": "", "content": "hi"})
        self.assertEqual(MessageAnalysis.objects.count(), 0)
        self.assertContains(r, "invalid-feedback")

    def test_stored_xss_is_escaped_on_result_page(self):
        self.client.post(reverse("message_scan"), {"message_type": "sms", "subject": "<b>x</b>", "content": "<img src=x onerror=alert(1)> act now please"})
        obj = MessageAnalysis.objects.get()
        page = self.client.get(reverse("message_detail", args=[obj.pk])).content.decode()
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;img src=x", page)


def _pdf_bytes():
    from reportlab.pdfgen import canvas
    b = io.BytesIO(); c = canvas.Canvas(b); c.drawString(72, 720, "Quarterly notes. Visit https://example.com/info"); c.save(); return b.getvalue()


def _docx_bytes():
    from docx import Document
    b = io.BytesIO(); d = Document(); d.add_paragraph("Please act now and send your password"); d.save(b); return b.getvalue()


def _xlsx_bytes():
    from openpyxl import Workbook
    b = io.BytesIO(); wb = Workbook(); wb.active.append(["name", "amount"]); wb.save(b); return b.getvalue()


def _png_bytes():
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (4, 4), "green").save(b, "PNG"); return b.getvalue()


class DocumentScannerViewTests(LoggedInCase):
    def upload(self, name, data, ctype="application/octet-stream"):
        return self.client.post(reverse("document_scan"), {"file": SimpleUploadedFile(name, data, content_type=ctype)})

    def test_page_renders_dropzone(self):
        r = self.client.get(reverse("document_scan"))
        self.assertContains(r, "data-dropzone")
        self.assertContains(r, "ClamAV")

    def test_each_supported_format_is_analysed_and_hashed(self):
        import hashlib
        cases = {"a.pdf": _pdf_bytes(), "b.docx": _docx_bytes(), "c.xlsx": _xlsx_bytes(), "d.png": _png_bytes(),
                 "e.txt": b"hello world", "f.csv": b"a,b\n1,2\n", "g.json": b'{"k": 1}', "h.xml": b"<a/>", "i.html": b"<p>hi</p>", "j.jpg": b"\xff\xd8\xff\xe0" + b"0" * 20}
        for name, data in cases.items():
            r = self.upload(name, data)
            self.assertEqual(r.status_code, 302, name)
            obj = DocumentAnalysis.objects.filter(user=self.user, original_name=name).get()
            self.assertEqual(obj.sha256, hashlib.sha256(data).hexdigest(), name)
            self.assertEqual(obj.file_size, len(data))
            page = self.client.get(reverse("document_detail", args=[obj.pk]))
            self.assertContains(page, obj.sha256)

    def test_text_extraction_preview_stored(self):
        self.upload("b.docx", _docx_bytes())
        self.assertIn("act now", DocumentAnalysis.objects.get().extracted_text_preview)

    def test_inconclusive_is_never_labelled_safe(self):
        self.upload("e.txt", b"just some harmless notes")
        obj = DocumentAnalysis.objects.get()
        self.assertEqual(obj.verdict, "inconclusive")
        page = self.client.get(reverse("document_detail", args=[obj.pk])).content.decode()
        self.assertIn("cannot call this file clean", page)
        self.assertNotIn(">Safe<", page)
        self.assertNotRegex(page, r"(?i)(no malware|virus[- ]free|clean file|is safe to open|verified safe)")

    def test_html_with_script_is_flagged_and_opens_incident(self):
        self.upload("x.html", b"<html><script>alert(1)</script></html>")
        obj = DocumentAnalysis.objects.get()
        self.assertEqual(obj.verdict, "suspicious")
        self.assertEqual(Incident.objects.get().source_kind, "document")

    def test_rejections_do_not_store_anything(self):
        for name, data in [("evil.exe", b"MZ\x90\x00"), ("fake.pdf", b"not a pdf"), ("empty.txt", b""), ("fake.png", b"GIF89a")]:
            r = self.upload(name, data)
            self.assertEqual(r.status_code, 200, name)
            self.assertContains(r, "data-file-error")
        self.assertEqual(DocumentAnalysis.objects.count(), 0)

    def test_oversize_rejected(self):
        r = self.upload("big.txt", b"a" * (10 * 1024 * 1024 + 1))
        self.assertContains(r, "Maximum upload size")
        self.assertEqual(DocumentAnalysis.objects.count(), 0)

    def test_filename_traversal_is_neutralised(self):
        self.upload("../../etc/passwd.txt", b"data data")
        self.assertEqual(DocumentAnalysis.objects.get().original_name, "passwd.txt")

    def test_uploaded_bytes_are_not_retained_on_disk(self):
        from django.conf import settings
        self.upload("e.txt", b"keep nothing")
        media = settings.MEDIA_ROOT
        self.assertFalse(media.exists() and any(media.rglob("*.txt")))


class IncidentTests(LoggedInCase):
    def make(self, **kw):
        d = dict(user=self.user, title="Phishing email at work", description="details", severity="high", status="open"); d.update(kw)
        return Incident.objects.create(**d)

    def test_create_incident_via_form_logs_history(self):
        r = self.client.post(reverse("incident_create"), {"title": "Fake job offer", "description": "asked for fee", "severity": "medium", "status": "open"})
        inc = Incident.objects.get()
        self.assertRedirects(r, reverse("incident_detail", args=[inc.pk]))
        self.assertEqual(inc.events.first().kind, "created")

    def test_create_validation(self):
        r = self.client.post(reverse("incident_create"), {"title": "", "severity": "medium", "status": "open"})
        self.assertEqual(Incident.objects.count(), 0)
        self.assertContains(r, "invalid-feedback")

    def test_update_logs_status_and_severity_changes_and_resolved_at(self):
        inc = self.make()
        self.client.post(reverse("incident_update", args=[inc.pk]), {"title": inc.title, "description": "details", "severity": "critical", "status": "resolved"})
        inc.refresh_from_db()
        self.assertIsNotNone(inc.resolved_at)
        kinds = set(inc.events.values_list("kind", flat=True))
        self.assertTrue({"status", "severity"} <= kinds)
        self.client.post(reverse("incident_update", args=[inc.pk]), {"title": inc.title, "description": "details", "severity": "critical", "status": "open"})
        inc.refresh_from_db()
        self.assertIsNone(inc.resolved_at)

    def test_add_note_and_detail_page(self):
        inc = self.make()
        self.client.post(reverse("incident_note", args=[inc.pk]), {"note": "Called the bank"})
        page = self.client.get(reverse("incident_detail", args=[inc.pk]))
        self.assertContains(page, "Called the bank")
        self.assertContains(page, "History")

    def test_empty_note_is_rejected(self):
        inc = self.make()
        self.client.post(reverse("incident_note", args=[inc.pk]), {"note": ""})
        self.assertEqual(inc.events.filter(kind="note").count(), 0)

    def test_delete_is_post_only_and_removes(self):
        inc = self.make()
        self.assertEqual(self.client.get(reverse("incident_delete", args=[inc.pk])).status_code, 405)
        self.client.post(reverse("incident_delete", args=[inc.pk]))
        self.assertEqual(Incident.objects.count(), 0)

    def test_search_filter_and_pagination(self):
        for i in range(15):
            self.make(title=f"Case {i}", severity="low" if i % 2 else "critical", status="resolved" if i % 3 == 0 else "open")
        self.assertContains(self.client.get(reverse("incidents")), "Showing 1 to 12 of 15")
        self.assertContains(self.client.get(reverse("incidents") + "?page=2"), "Showing 13 to 15 of 15")
        r = self.client.get(reverse("incidents") + "?q=Case 14")
        self.assertEqual(len(r.context["page_obj"]), 1)
        r = self.client.get(reverse("incidents") + "?status=resolved")
        self.assertTrue(all(i.status == "resolved" for i in r.context["page_obj"]))
        r = self.client.get(reverse("incidents") + "?severity=high")
        self.assertTrue(all(i.severity in ("high", "critical") for i in r.context["page_obj"]))
        self.assertContains(self.client.get(reverse("incidents") + "?q=zzzz"), "No incidents match")

    def test_empty_state(self):
        self.assertContains(self.client.get(reverse("incidents")), "No incidents yet")

    def test_cannot_touch_other_users_incident(self):
        other = make_user("eve")
        inc = Incident.objects.create(user=other, title="private")
        for name in ["incident_detail", "incident_update"]:
            self.assertEqual(self.client.get(reverse(name, args=[inc.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("incident_delete", args=[inc.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("incident_note", args=[inc.pk]), {"note": "x"}).status_code, 404)
        self.assertNotContains(self.client.get(reverse("incidents")), "private")


class HistoryReportsDashboardTests(LoggedInCase):
    def seed(self):
        self.client.post(reverse("scan"), {"url": "http://bit.ly/login"})
        self.client.post(reverse("scan"), {"url": "https://example.com"})
        self.client.post(reverse("message_scan"), {"message_type": "sms", "subject": "", "content": "urgent send your PIN now please"})
        self.client.post(reverse("document_scan"), {"file": SimpleUploadedFile("n.txt", b"plain notes")})

    def test_dashboard_empty_state_has_no_invented_numbers(self):
        r = self.client.get(reverse("dashboard"))
        self.assertContains(r, "No activity yet")
        self.assertEqual(r.context["s"]["total"], 0)
        self.assertNotContains(r, "chart-data")

    def test_dashboard_numbers_match_database(self):
        self.seed()
        r = self.client.get(reverse("dashboard"))
        s = r.context["s"]
        self.assertEqual(s["total"], 4)
        self.assertEqual(s["suspicious"], 2)
        self.assertEqual(s["no_indicators"], 2)
        self.assertEqual(s["malicious"], 0)
        self.assertEqual(s["open_incidents"], 2)
        self.assertContains(r, "chart-data")
        self.assertEqual(sum(r.context["chart"]["activity"]["values"]), 4)
        self.assertEqual(sum(r.context["chart"]["distribution"]["values"]), 4)

    def test_dashboard_is_per_user(self):
        self.seed()
        other = Client(); make_user("zoe"); other.login(username="zoe", password=PW)
        self.assertEqual(other.get(reverse("dashboard")).context["s"]["total"], 0)

    def test_history_tabs_search_and_filter(self):
        self.seed()
        self.assertContains(self.client.get(reverse("scan_history")), "bit.ly")
        r = self.client.get(reverse("scan_history") + "?tab=url&verdict=suspicious")
        self.assertEqual([x.normalized_host for x in r.context["page_obj"]], ["bit.ly"])
        r = self.client.get(reverse("scan_history") + "?tab=url&verdict=none")
        self.assertEqual([x.normalized_host for x in r.context["page_obj"]], ["example.com"])
        r = self.client.get(reverse("scan_history") + "?q=n.txt")  # global search lands on the tab with matches
        self.assertEqual(r.context["tab"], "document")
        self.assertContains(self.client.get(reverse("scan_history") + "?tab=message"), "SMS")
        self.assertContains(self.client.get(reverse("scan_history") + "?q=nothing-matches"), "No matches")
        self.assertEqual(self.client.get(reverse("scan_history") + "?tab=bogus&page=junk").status_code, 200)

    def test_reports_page_and_pdfs(self):
        self.seed()
        self.assertEqual(self.client.get(reverse("reports")).status_code, 200)
        for kind, model in [("url", Scan), ("message", MessageAnalysis), ("document", DocumentAnalysis)]:
            pk = model.objects.first().pk
            r = self.client.get(reverse("report_download", args=[kind, pk]))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r["Content-Type"], "application/pdf")
            self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get("/scanner/reports/bogus/1/").status_code, 404)

    def test_csv_exports_and_formula_injection_guard(self):
        self.client.post(reverse("incident_create"), {"title": "=HYPERLINK(\"http://evil\")", "description": "+cmd", "severity": "low", "status": "open"})
        r = self.client.get(reverse("export_csv", args=["incidents"]))
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        rows = list(csv.reader(io.StringIO(r.content.decode())))
        self.assertEqual(rows[0][:3], ["id", "created_at", "title"])
        self.assertTrue(rows[1][2].startswith("'="))
        self.assertTrue(rows[1][6].startswith("'+"))
        self.seed()
        for kind in ["urls", "messages", "documents"]:
            self.assertEqual(self.client.get(reverse("export_csv", args=[kind])).status_code, 200)
        self.assertEqual(self.client.get(reverse("export_csv", args=["nope"])).status_code, 404)

    def test_notifications_and_mark_read(self):
        self.seed()
        r = self.client.get(reverse("dashboard"))
        self.assertGreaterEqual(r.context["notifications_unread"], 1)
        self.assertEqual(self.client.post(reverse("notifications_read")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dashboard")).context["notifications_unread"], 0)
        self.assertEqual(self.client.get(reverse("notifications_read")).status_code, 405)

    def test_every_authenticated_page_renders(self):
        self.seed()
        inc = Incident.objects.first()
        names = [("dashboard", []), ("scan", []), ("scan_history", []), ("message_scan", []), ("document_scan", []), ("incidents", []),
                 ("incident_create", []), ("incident_detail", [inc.pk]), ("incident_update", [inc.pk]), ("reports", []), ("profile", []),
                 ("account_settings", []), ("education", []), ("education_article", ["mobile-money-safety"]),
                 ("scan_detail", [Scan.objects.first().pk]), ("message_detail", [MessageAnalysis.objects.first().pk]),
                 ("document_detail", [DocumentAnalysis.objects.first().pk]), ("password_change", [])]
        for n, a in names:
            r = self.client.get(reverse(n, args=a))
            self.assertEqual(r.status_code, 200, n)
            self.assertContains(r, "<title>", msg_prefix=n)

    def test_education_categories_and_articles(self):
        from education.content import ARTICLES, CATEGORY_MAP
        for a in ARTICLES:
            self.assertIn(a["category"], CATEGORY_MAP)
            self.assertEqual(self.client.get(reverse("education_article", args=[a["slug"]])).status_code, 200, a["slug"])
        r = self.client.get(reverse("education") + "?category=phishing")
        self.assertTrue(all(x["category"] == "phishing" for x in r.context["articles"]))
        self.assertEqual(self.client.get(reverse("education") + "?category=bogus").status_code, 200)


class APITests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.user = make_user("apiuser")
        self.api = APIClient(); self.api.force_authenticate(self.user)

    def test_requires_authentication(self):
        anon = APIClient()
        for name in ["api-url-scan", "api-message-scan", "api-document-scan", "api-scans", "api-messages", "api-documents", "api-incidents", "api-stats"]:
            self.assertIn(anon.get(reverse(name)).status_code, (401, 403, 405), name)

    def test_url_scan_creates_record_and_incident(self):
        r = self.api.post(reverse("api-url-scan"), {"submitted_url": "http://bit.ly/login"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["verdict"], "suspicious")
        self.assertEqual(r.data["risk_level"], "medium")
        self.assertEqual(Incident.objects.filter(user=self.user, source_kind="url").count(), 1)
        self.assertEqual(self.api.post(reverse("api-url-scan"), {"submitted_url": "nonsense"}, format="json").status_code, 400)

    def test_message_scan_and_lists(self):
        r = self.api.post(reverse("api-message-scan"), {"message_type": "whatsapp", "content": "act now send your PIN"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.api.post(reverse("api-message-scan"), {"message_type": "fax", "content": "x" * 20}, format="json").status_code, 400)
        listing = self.api.get(reverse("api-messages")).data
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[0]["message_type"], "whatsapp")

    def test_document_upload_api(self):
        r = self.api.post(reverse("api-document-scan"), {"file": SimpleUploadedFile("n.txt", b"hello")}, format="multipart")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(len(r.data["sha256"]), 64)
        bad = self.api.post(reverse("api-document-scan"), {"file": SimpleUploadedFile("x.exe", b"MZ")}, format="multipart")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("file", bad.data)

    def test_incident_crud_and_isolation(self):
        r = self.api.post(reverse("api-incidents"), {"title": "API incident", "severity": "high", "status": "open"}, format="json")
        self.assertEqual(r.status_code, 201)
        pk = r.data["id"]
        d = self.api.patch(reverse("api-incident-detail", args=[pk]), {"status": "resolved"}, format="json")
        self.assertEqual(d.status_code, 200)
        self.assertIsNotNone(Incident.objects.get(pk=pk).resolved_at)
        self.assertTrue(any(e["kind"] == "status" for e in self.api.get(reverse("api-incident-detail", args=[pk])).data["events"]))
        other = APIClient(); other.force_authenticate(make_user("intruder"))
        self.assertEqual(other.get(reverse("api-incident-detail", args=[pk])).status_code, 404)
        self.assertEqual(other.delete(reverse("api-incident-detail", args=[pk])).status_code, 404)
        self.assertEqual(self.api.delete(reverse("api-incident-detail", args=[pk])).status_code, 204)

    def test_scan_detail_and_stats(self):
        r = self.api.post(reverse("api-url-scan"), {"submitted_url": "https://example.com"}, format="json")
        self.assertEqual(self.api.get(reverse("api-scan-detail", args=[r.data["id"]])).status_code, 200)
        st = self.api.get(reverse("api-stats")).data
        self.assertEqual(st["summary"]["total"], 1)

    def test_session_api_enforces_csrf(self):
        c = Client(enforce_csrf_checks=True); c.login(username="apiuser", password=PW)
        r = c.post(reverse("api-url-scan"), {"submitted_url": "https://example.com"}, content_type="application/json")
        self.assertEqual(r.status_code, 403)


class SecurityTests(LoggedInCase):
    def test_forms_require_csrf(self):
        c = Client(enforce_csrf_checks=True); c.login(username="alice", password=PW)
        self.assertEqual(c.post(reverse("scan"), {"url": "https://example.com"}).status_code, 403)
        self.assertEqual(c.post(reverse("incident_create"), {"title": "x"}).status_code, 403)

    def test_rendered_forms_include_csrf_token(self):
        for name in ["scan", "message_scan", "document_scan", "incident_create", "profile", "account_settings"]:
            self.assertContains(self.client.get(reverse(name)), "csrfmiddlewaretoken", msg_prefix=name)

    def test_no_external_hosts_in_rendered_pages(self):
        for name in ["home", "dashboard", "scan"]:
            html = self.client.get(reverse(name)).content.decode()
            self.assertNotIn("cdn.jsdelivr.net", html)
            self.assertNotIn("fonts.googleapis.com", html)

    def test_security_headers(self):
        r = self.client.get(reverse("home"))
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r["X-Frame-Options"], "DENY")


class ThrottleScopeTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.c = APIClient(); self.c.force_authenticate(make_user("thr"))

    def test_scan_limit_does_not_block_browsing(self):
        from api.throttles import AnalysisThrottle
        with mock.patch.dict(AnalysisThrottle.THROTTLE_RATES, {"analysis": "2/hour"}):
            codes = [self.c.post(reverse("api-url-scan"), {"submitted_url": "https://example.com"}, format="json").status_code for _ in range(3)]
            self.assertEqual(codes, [201, 201, 429])
            for _ in range(10):
                self.assertEqual(self.c.get(reverse("api-scans")).status_code, 200)    # reads are on the generous limit
