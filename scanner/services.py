from urllib.parse import urlparse
import hashlib, ipaddress, re, shutil, subprocess, tempfile
from pathlib import Path
from django.utils.html import escape
from django.utils.safestring import mark_safe

SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "is.gd", "ow.ly"}
SUSPICIOUS_WORDS = {"login", "verify", "account", "password", "secure", "update", "wallet", "confirm", "urgent", "claim", "prize", "suspended"}
URGENCY = ("immediately", "within 24 hours", "act now", "urgent", "final warning", "account suspended", "verify now")
CREDENTIALS = ("password", "pin", "otp", "one-time password", "login details", "bank details", "cvv")
PAYMENT = ("send money", "pay now", "mpesa", "m-pesa", "transaction fee", "processing fee", "unlock your", "claim your prize")

def _hits(text, terms):
    """Return the terms found in text as whole words/phrases (not inside longer words)."""
    low = text.lower()
    return [t for t in terms if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", low)]


def analyze_url(value):
    parsed = urlparse(value.strip()); host = (parsed.hostname or "").lower().rstrip("."); findings=[]; score=0
    if parsed.scheme != "https": findings.append("The link does not use HTTPS, so the connection to the site is not encrypted."); score += 15
    try: ipaddress.ip_address(host); findings.append("The link points to a string of numbers (an IP address) instead of a normal website name. Genuine services rarely do this."); score += 25
    except ValueError: pass
    if host in SHORTENERS: findings.append("The link is shortened, which hides where it really leads."); score += 20
    if host.startswith("xn--") or ".xn--" in host: findings.append("The website name uses special encoded characters, a trick sometimes used to imitate a well-known site."); score += 20
    if len(host)>45: findings.append("The website name is unusually long, which can be used to hide the real owner of the site."); score += 10
    if host.count("-")>=3: findings.append("The website name contains several hyphens, a pattern common in imitation sites."); score += 10
    matched=sorted(w for w in SUSPICIOUS_WORDS if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", value.lower()))
    if matched: findings.append("The address contains words often used to bait people (such as login or verify): "+", ".join(matched)+"."); score += min(25,5*len(matched))
    score=min(score,100)
    if not findings: findings.append("None of the warning signs we check for were found in this link.")
    return {"host":host,"score":score,"verdict":"suspicious" if score>=25 else "safe","findings":findings}

def analyze_message(text):
    t=text.lower(); findings=[]; score=0
    if _hits(t, URGENCY): findings.append("The message uses urgent or pressuring language that may be meant to rush you into acting."); score+=20
    hits=_hits(t, CREDENTIALS)
    if hits: findings.append("The message mentions private security details (like a PIN, password or one-time code): "+", ".join(hits)+"."); score+=25
    hits=_hits(t, PAYMENT)
    if hits: findings.append("The message talks about paying a fee, sending money or claiming a prize: "+", ".join(hits)+"."); score+=20
    urls=re.findall(r"https?://[^\s<>]+|www\.[^\s<>]+", text, re.I)
    if urls:
        findings.append(f"The message contains {len(urls)} link(s). Review each destination independently before opening."); score+=10
        for url in urls[:3]:
            candidate=url if url.startswith("http") else "http://"+url
            result=analyze_url(candidate)
            if result["score"]>=25: findings.append("One of the links in the message has warning signs: "+url[:180]); score+=15
    if not findings: findings.append("None of the warning signs we check for were found. This does not prove the message is genuine.")
    score=min(score,100)
    return {"score":score,"verdict":"suspicious" if score>=25 else "inconclusive","findings":findings}

ALLOWED_EXTENSIONS={".pdf",".docx",".xlsx",".csv",".txt",".html",".htm",".xml",".json",".png",".jpg",".jpeg"}
MAX_FILE_SIZE=10*1024*1024

def _extract_text(path, ext):
    try:
        if ext==".pdf":
            from pypdf import PdfReader
            reader=PdfReader(str(path)); return "\n".join((p.extract_text() or "") for p in reader.pages[:30])[:200000]
        if ext==".docx":
            from docx import Document
            doc=Document(str(path)); return "\n".join(p.text for p in doc.paragraphs)[:200000]
        if ext==".xlsx":
            from openpyxl import load_workbook
            wb=load_workbook(path, read_only=True, data_only=False); out=[]
            for ws in wb.worksheets[:10]:
                for row in ws.iter_rows(max_row=500, values_only=True): out.append(" ".join(str(v) for v in row if v is not None))
            wb.close(); return "\n".join(out)[:200000]
        if ext in {".txt",".csv",".html",".htm",".xml",".json"}: return path.read_text(encoding="utf-8",errors="replace")[:200000]
        return ""
    except Exception: return ""

def analyze_document(uploaded_file):
    name=Path(uploaded_file.name).name; ext=Path(name).suffix.lower(); size=uploaded_file.size
    if ext not in ALLOWED_EXTENSIONS: raise ValueError("Unsupported file type. Allowed: PDF, DOCX, XLSX, CSV, TXT, HTML, XML, JSON, PNG and JPG.")
    if size>MAX_FILE_SIZE: raise ValueError("File exceeds the 10 MB upload limit.")
    if size==0: raise ValueError("The uploaded file is empty.")
    digest=hashlib.sha256(); chunks=[]
    for chunk in uploaded_file.chunks(): digest.update(chunk); chunks.append(chunk)
    raw=b"".join(chunks)
    # Basic signature checks prevent simple extension spoofing for common binary formats.
    signatures={".pdf":raw.startswith(b"%PDF"),".png":raw.startswith(b"\x89PNG\r\n\x1a\n"),".jpg":raw.startswith(b"\xff\xd8\xff"),".jpeg":raw.startswith(b"\xff\xd8\xff"),".docx":raw.startswith(b"PK"),".xlsx":raw.startswith(b"PK")}
    if ext in signatures and not signatures[ext]: raise ValueError("The file contents do not match the selected file extension.")
    findings=[]; score=0; extracted=""; av_ran=False
    with tempfile.TemporaryDirectory(prefix="salamanet-") as tmp:
        path=Path(tmp)/("upload"+ext); path.write_bytes(raw)
        extracted=_extract_text(path,ext)
        # ClamAV is optional; only report a positive signature if the scanner is installed and returns FOUND.
        clamscan=shutil.which("clamscan")
        if clamscan:
            try:
                proc=subprocess.run([clamscan,"--no-summary",str(path)],capture_output=True,text=True,timeout=25)
                if "FOUND" in proc.stdout: findings.append("The antivirus engine (ClamAV) recognised this file as known malware."); score=100; av_ran=True
                elif proc.returncode not in (0,1): findings.append("The antivirus check could not be completed, so treat this file as unverified.")
                else: av_ran=True
            except Exception: findings.append("The antivirus check was unavailable, so treat this file as unverified.")
        else: findings.append("Antivirus scanning is not set up on this server, so the file was not checked for known viruses.")
    low=extracted.lower()
    if re.search(r"https?://|www\.",low): findings.append("The text inside the file contains web links. Check where each one leads before visiting."); score=max(score,10)
    if _hits(low, URGENCY): findings.append("The document uses urgent or pressuring language of the kind scammers often use."); score=max(score,25)
    if _hits(low, CREDENTIALS): findings.append("The document mentions passwords, PINs or one-time codes, which genuine documents rarely ask for."); score=max(score,20)
    if ext in {".html",".htm"} and re.search(r"<script|javascript:",low): findings.append("This web page file contains active code (scripts). Do not open it in a normal browser unless you trust the sender."); score=max(score,35)
    if not findings: findings.append("None of the warning signs we check for were found. This is not proof that the file is safe.")
    verdict="malicious" if score==100 and any("recognised this file as known malware" in f for f in findings) else ("suspicious" if score>=25 else "inconclusive")
    return {"name":name,"size":size,"sha256":digest.hexdigest(),"detected_type":ext.lstrip("."),"score":min(score,100),"verdict":verdict,"findings":findings,"preview":extracted[:4000],"antivirus_ran":av_ran}


# ---------------------------------------------------------------------------
# Presentation helpers (no scoring changes): used by the message result page.
# ---------------------------------------------------------------------------
INDICATOR_GROUPS = (
    ("urgency", "Urgency and pressure", URGENCY),
    ("credentials", "Requests for credentials", CREDENTIALS),
    ("payment", "Payment, fee or prize language", PAYMENT),
)
_URL_RE = re.compile(r"https?://[^\s<>]+|www\.[^\s<>]+", re.I)


def message_indicator_groups(text):
    """Group the phrases that triggered the rules, for display. Pure read of the text."""
    groups = []
    for key, label, terms in INDICATOR_GROUPS:
        found = _hits(text, terms)
        if found:
            groups.append({"key": key, "label": label, "phrases": found})
    links = _URL_RE.findall(text)
    if links:
        groups.append({"key": "links", "label": "Links in the message", "phrases": links[:10]})
    return groups


def highlight_message(text):
    """HTML-escape the message, then wrap rule-matched phrases and links in <mark>."""
    spans = []
    low = text.lower()
    for key, _label, terms in INDICATOR_GROUPS:
        for term in terms:
            for m in re.finditer(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", low):
                spans.append((m.start(), m.end(), key))
    for m in _URL_RE.finditer(text):
        spans.append((m.start(), m.end(), "links"))
    spans.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    out, pos = [], 0
    for start, end, key in spans:
        if start < pos:
            continue  # overlapping match already covered
        out.append(escape(text[pos:start]))
        out.append(f'<mark class="hl hl-{key}">{escape(text[start:end])}</mark>')
        pos = end
    out.append(escape(text[pos:]))
    return mark_safe("".join(out))


RECOMMENDATIONS = {
    "url": {
        "critical": [], "none": [
            "No rule matched, which does not make the site safe. Check the domain spelling yourself before signing in.",
            "Type the address of your bank, mobile-money provider or employer directly instead of following a link.",
        ],
        "low": [
            "Treat the link with care: minor indicators were found. Check the domain spelling before entering anything.",
            "Prefer opening the organisation's official site or app yourself.",
        ],
        "medium": [
            "Do not enter passwords, PINs or card details on this site.",
            "Confirm the link with the sender through a different channel (a call or a known number).",
            "If you already entered details, change that password now and tell the organisation concerned.",
        ],
        "high": [
            "Do not open this link. Do not enter any credentials or payment details.",
            "Report the message or site to the organisation it imitates and delete it.",
            "If you already visited or entered details, change affected passwords and contact your bank or provider immediately.",
        ],
    },
    "message": {
        "none": [
            "No rule matched, which does not establish that the message is genuine.",
            "If it asks for money, codes or personal details, verify the sender through a trusted channel first.",
        ],
        "low": ["Some minor indicators were found. Verify the sender before replying or opening any link."],
        "medium": [
            "Do not reply, click links or share any code, PIN or password.",
            "Verify through an official number or app you already trust, not contact details inside the message.",
            "Block and report the sender on the platform where it arrived.",
        ],
        "high": [
            "Do not respond, click anything or send money. Delete the message after reporting it.",
            "Never share an OTP, PIN or password. Genuine providers do not ask for them by message.",
            "If you already shared details or sent money, contact your bank or mobile-money provider at once and record an incident.",
        ],
    },
    "document": {
        "none": [
            "No indicator was found by the available checks. This is not proof the file is safe.",
            "Only open files from senders you can verify, and keep your software updated.",
        ],
        "low": ["Minor indicators were found. Confirm the sender before opening, and avoid enabling macros or active content."],
        "medium": [
            "Do not open this file on a device that holds important data. Confirm the sender first.",
            "Do not enable macros, editing or external content if the file asks you to.",
        ],
        "high": ["Do not open this file. Delete it and report it to your IT or security contact."],
        "critical": [
            "Do not open this file. An antivirus signature matched it.",
            "Delete it, run a full antivirus scan, and report it to your IT or security contact.",
        ],
    },
}


def recommendations_for(kind, level):
    table = RECOMMENDATIONS[kind]
    if level == "unknown":
        level = "none"
    return table.get(level) or table.get("high") or []


# Plain-language answers to the five questions every result page answers.
_SUBJECT = {"url": "this link", "message": "this message", "document": "this file"}

VERDICT_TEXT = {
    "none": ("We did not find any of the warning signs we check for.",
             "Nothing we checked looked suspicious. That is encouraging, but it is not a guarantee: new scams can pass every check."),
    "unknown": ("We could not reach a clear conclusion.",
                "Nothing suspicious was found, but an important check (antivirus scanning) was not available, so we cannot say more."),
    "low": ("We found a small number of minor warning signs.", "Probably nothing serious, but it is worth a quick second look."),
    "medium": ("We found warning signs that scams often use.", "Yes, something looks suspicious. Treat it with caution until you have checked it another way."),
    "high": ("We found several strong warning signs.", "Yes. This has multiple features of a scam or an attack. Do not trust it."),
    "critical": ("An antivirus engine recognised this file as known malware.", "Yes. This file is dangerous."),
}

AVOID = {
    "url": {
        "none": ["Do not assume the site is genuine just because nothing was flagged.", "Do not type passwords or card details unless you are sure of the website name."],
        "low": ["Do not enter passwords or card details until you have checked the website name carefully."],
        "medium": ["Do not enter passwords, PINs or card details.", "Do not forward the link to friends or colleagues.", "Do not trust the page because it looks professional."],
        "high": ["Do not open the link.", "Do not enter any details or make any payment.", "Do not forward it, even to warn others, without a clear warning."],
    },
    "message": {
        "none": ["Do not send money or codes because the message sounds friendly.", "Do not assume it is genuine because we found nothing."],
        "low": ["Do not click any link until you have confirmed who sent it."],
        "medium": ["Do not reply or click any link.", "Do not share any PIN, password or one-time code.", "Do not call phone numbers written in the message."],
        "high": ["Do not reply, click links or send money.", "Do not share any code, PIN or password, even if they sound official.", "Do not keep the message, report it first, then delete it."],
    },
    "document": {
        "none": ["Do not enable macros or editing unless you trust the sender."],
        "low": ["Do not click links inside the file until you know where they lead.", "Do not enable macros or editing."],
        "medium": ["Do not open this file on a device that holds important data.", "Do not enable macros, editing or external content."],
        "high": ["Do not open the file.", "Do not forward it to anyone."],
        "critical": ["Do not open the file.", "Do not forward it to anyone.", "Do not restore it if your antivirus removes it."],
    },
}


def avoid_for(kind, level):
    if level == "unknown":
        level = "none"
    table = AVOID[kind]
    return table.get(level) or table.get("high") or []


def verdict_text(level):
    return VERDICT_TEXT.get(level, VERDICT_TEXT["high"])
