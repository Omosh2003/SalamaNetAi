from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from scanner.models import risk_level_for, RISK_LABELS
from scanner.services import analyze_url

from education.content import ARTICLE_MAP, CATEGORY_MAP

from . import stats

THREATS = [
    ("bi-phone", "Mobile money scams", "Fake reversal requests, prize fees and impostor customer-care calls that target M-Pesa and similar wallets."),
    ("bi-briefcase", "Fake job advertisements", "Recruitment posts that charge a fee, or collect IDs and bank details, before any real interview."),
    ("bi-mortarboard", "Fake scholarship notices", "Awards that need an upfront payment, imitating real universities and funds."),
    ("bi-whatsapp", "SMS and WhatsApp scams", "Hijacked accounts, family emergencies and links promising refunds or prizes."),
    ("bi-envelope-exclamation", "Phishing emails and sites", "Look-alike login pages and urgent warnings meant to steal passwords and codes."),
    ("bi-file-earmark-x", "Malicious documents", "Invoices, CVs and forms carrying risky links or active content."),
]
FAQS = [
    ("Does SalamaNet AI visit the links I check?", "No. A link is analysed as text only. Nothing is opened, downloaded or run on your behalf."),
    ("If a result says no indicators found, is it safe?", "No. It means the available rules found nothing. A new or well-made scam can pass every rule, so always verify requests for money, codes or logins through a channel you already trust."),
    ("Is this machine learning?", "Not yet. Detection today uses transparent rules that explain every finding. The rule score is a tally, not a probability. Trained models are planned."),
    ("What happens to the files I upload?", "They are inspected in a temporary folder and deleted. We keep the file name, size, SHA-256 fingerprint, findings and a text preview of up to 4,000 characters in your account history."),
    ("Which file types can I upload?", "PDF, DOCX, XLSX, CSV, TXT, HTML, XML, JSON, PNG and JPG, up to 10 MB. Executables and archives are not accepted."),
    ("Can I delete my data?", "Yes. Settings lets you export your history as CSV and permanently delete your account and everything linked to it."),
    ("Does it detect financial fraud?", "It highlights transactions that look unusual using clear rules, and explains each one. It cannot tell you that a transaction is fraud: unusual and fraudulent are different. A person has to check, and the platform records the decision. It analyses data when you import or save it, not in real time."),
    ("Who can use the financial tools?", "People with the Financial Analyst or Administrator role. An administrator sets roles. Everyone else uses the link, message and file checks, incidents and the learning centre."),
    ("Who is it for?", "Students, individuals, small businesses and institutions who want a plain-language second opinion on something suspicious, and a record of what they found."),
]

SAMPLE_URL = "http://mpesa-verify-reward.example/claim"


def home(request):
    # The illustration on the landing page is produced by the real rule engine, not hardcoded.
    a = analyze_url(SAMPLE_URL)
    level = risk_level_for(a["score"], a["verdict"])
    sample = {"url": SAMPLE_URL, "score": a["score"], "findings": a["findings"], "level": level, "label": RISK_LABELS[level]}
    learn = []
    for slug in ("mobile-money-safety", "fake-jobs-and-scholarships", "spot-phishing"):
        a = dict(ARTICLE_MAP[slug]); a["icon"] = CATEGORY_MAP[a["category"]][1]; learn.append(a)
    return render(request, "core/home.html", {"sample": sample, "learn": learn, "threats": THREATS, "faqs": FAQS})


@login_required
def dashboard(request):
    s = stats.summary(request.user)
    chart = {
        "distribution": {"labels": ["No indicators found", "Suspicious", "Malicious signature"],
                         "values": [s["no_indicators"], s["suspicious"], s["malicious"]]},
        "activity": stats.daily_activity(request.user, 14),
    }
    from accounts.models import UserProfile
    prof, _ = UserProfile.objects.get_or_create(user=request.user)
    steps = [("Check a link you were sent", "scan", s["totals"]["url"] > 0), ("Check a message you are unsure about", "message_scan", s["totals"]["message"] > 0),
             ("Inspect a file or attachment", "document_scan", s["totals"]["document"] > 0)]
    fraud = None
    if request.user.has_perm("transactions.view_transaction"):
        from transactions.models import FraudAlert, Transaction
        from transactions.permissions import visible
        txs = visible(Transaction.objects.all(), request.user)
        alerts = visible(FraudAlert.objects.select_related("transaction"), request.user)
        fraud = {"total": txs.count(), "flagged": txs.exclude(risk_level__in=["", "normal"]).count(), "open": alerts.exclude(status="resolved").count(),
                 "recent_alerts": alerts.exclude(status="resolved")[:4], "recent_tx": txs.select_related("owner")[:5]}
        steps.append(("Import your transactions", "import_start" if request.user.has_perm("transactions.import_transactions") else "tx_list", fraud["total"] > 0))
    checklist = [{"label": l, "url": u, "done": d} for l, u, d in steps]
    return render(request, "core/dashboard.html", {
        "s": s, "chart": chart, "fraud": fraud,
        "activity": stats.recent_activity(request.user, 8),
        "recommendations": stats.recommendations(request.user, s),
        "welcome": not prof.welcome_seen, "checklist": checklist,
        "show_checklist": not prof.checklist_dismissed and not all(c["done"] for c in checklist),
    })


@login_required
@require_POST
def notifications_read(request):
    request.session["notif_seen_at"] = timezone.now().isoformat()
    return JsonResponse({"ok": True})


def handler403(request, exception=None):
    text = str(exception) if exception and str(exception) else ""
    return render(request, "errors/403.html", {"exception": text}, status=403)


def handler404(request, exception):
    return render(request, "errors/404.html", status=404)


def handler500(request):
    # Rendered without a request context so the error page cannot fail on the same problem.
    from django.http import HttpResponse
    from django.template.loader import render_to_string
    return HttpResponse(render_to_string("errors/500.html"), status=500)
