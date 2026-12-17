# SalamaNet AI

> **STATUS: work in progress (see `HANDOVER_NOTES.md`).** The cybersecurity tools, roles, audit log and the financial fraud module (import, detection, alerts, analytics, settings) are built and tested. The README below is being updated: the sections marked *NEW* are current; older sections may not mention every change yet.


A Django cybersecurity awareness and analysis platform. Users check suspicious **links, messages and files**, learn how scams work, and track **security incidents** from a Security-Operations-style dashboard.

> **Honest scope.** Detection is **rule-based**, not machine learning. A score is a tally of matched rules, not a probability. "No indicators found" and "Inconclusive" never mean "safe". Links are analysed as text and never visited. See [Known limitations](#known-limitations).

## NEW: Financial fraud intelligence

Open **Financial fraud** in the sidebar (Financial Analyst and Administrator roles only).

1. **Import transactions**: upload CSV/XLSX, match columns (guessed automatically), review what will be imported or skipped, then confirm. Nothing is imported before you confirm; the temporary upload is deleted afterwards (run `python manage.py cleanup_imports` daily to remove abandoned uploads).
2. **Detection** (`transactions/services/detection.py`, Pandas + NumPy): explainable rules, each adding fixed points: much larger than the account's usual amount (robust median/MAD), very large amount, many payments in minutes, repeated payment, night-time, two places in a short time, unusually busy day, large payment to a new recipient, duplicate reference in the file. Score = sum of points (max 100). Levels: Normal, Suspicious (from 30), High risk (from 60). All thresholds are editable in *Detection settings*. **The score is a rule tally, not a probability of fraud, and flagged means unusual, not proven fraud.** Accounts with fewer than 8 transactions have no baseline and the "usual pattern" rules are skipped (and the page says so).
3. **Alerts** are created for Suspicious and High-risk transactions. A person acknowledges and resolves them (confirmed fraud / genuine / could not be determined). The system never labels anything "confirmed fraud" by itself.
4. **Analytics** (Chart.js in the browser; Matplotlib charts inside the PDF report), CSV export, PDF report.
5. **Practice data**: `sample_data/synthetic_transactions.csv` and `.xlsx` (made-up; regenerate with `python sample_data/generate_synthetic_dataset.py`). 306 rows: 300 valid, 6 deliberately bad.

## NEW: Roles and permissions

| Role | Can do |
|---|---|
| Standard User | Link/message/file checks, own incidents, learning centre |
| Security Analyst | Everything above, plus view and update **everyone's** incidents |
| Financial Analyst | Standard + the financial fraud tools on **their own** transaction data |
| Administrator | Everything; view (not edit) all users' transactions and alerts; manage users and roles; audit log |

New accounts are Standard Users. Change a role at **Administration > Users and roles**. Create the first administrator with `python manage.py createsuperuser`. Every security-relevant action (login, failed login, role change, scans, imports, transaction and alert changes, exports) is written to the audit log.

## NEW: Interface

Purple light/dark theme (toggle in the top bar, remembered per browser), collapsible sidebar, guided step-by-step checks, plain-language results (what we found / is it suspicious / why / what to do / what to avoid), first-login welcome tour and getting-started checklist, `?` help tips for technical words.

## NEW: API changes since the first release

New endpoints under `/api/v1/`: `transactions/` (CRUD, filters, sorting, pagination), `transactions/imports/` (upload, validate, confirm, cancel), `fraud-alerts/`, `transactions/analytics/`, `transactions/report.pdf`, `transactions/export/`, `transactions/detection-settings/`. List endpoints of the new module are paginated (`page`, `page_size`); the older scanner list endpoints are not yet. **Throttling changed**: scan submissions 120/hour, uploads 60/hour, everything else 3000/hour (previously 120/hour for every request).


## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.10+, Django 5.x, Django REST Framework |
| Database | PostgreSQL (production) or SQLite (default for local development) |
| Frontend | Django templates, HTML5, CSS3, JavaScript, Bootstrap 5.3 |
| Charts / icons / fonts | Chart.js 4, Bootstrap Icons, Bricolage Grotesque, Instrument Sans, JetBrains Mono, all **vendored in `static/vendor/`** so the app works offline |
| Reports | ReportLab (PDF) and CSV export |
| File parsing | pypdf, python-docx, openpyxl, Pillow; optional ClamAV |
| Static files | WhiteNoise (used when `DJANGO_DEBUG=0`) |

No Node.js is needed to run the application. Node is only used for the optional front-end tests.

## Features

- **Public site:** landing page with a working "check this link" form, tool overview, how it works, threat categories, honest capability table, privacy section, FAQ.
- **Accounts:** register, login, logout, password reset by email, password change, profile, settings, account deletion (password-confirmed).
- **Dashboard:** real counts, 14-day activity chart, threat distribution, recent activity feed, derived recommendations, notification centre, quick check (uses the REST API).
- **URL scanner:** validation, loading state, risk level, rule score, explanations, recommendations, PDF report.
- **Message scanner:** SMS, WhatsApp, email and social-media messages; suspicious phrases highlighted and grouped; recommendations; PDF report.
- **File scanner:** drag and drop, type and size validation, real upload progress, SHA-256, metadata, text preview, findings, PDF report. Optional ClamAV.
- **Incidents:** automatic creation from flagged results (one per source, no duplicates), manual reporting, severity and status, search and filters, pagination, notes, full history timeline, delete with confirmation.
- **History and reports:** searchable, filterable history; analytics; CSV export of links, messages, files and incidents; per-item PDFs.
- **Learning centre:** 10 guides in 7 categories (awareness, phishing, fraud, passwords, social engineering, mobile money, practical).
- **Platform:** responsive sidebar and mobile menu, breadcrumbs, toasts, confirmation dialogs, empty and error states, custom 404 and 500 pages, accessibility basics (skip link, focus states, labels, reduced motion).

## Project structure

```
config/        settings, root URLs, WSGI
core/          landing page, dashboard, stats helpers, context processor, template tags
accounts/      registration, profile, settings, account deletion
scanner/       models, services (detection rules), workflow, views, forms, reports, tests, migrations
education/     learning-centre content and views
api/           Django REST Framework endpoints
templates/     layouts/, partials/, core/, scanner/, accounts/, education/, registration/, errors/
static/        css/salamanet.css, js/app.js, js/charts.js, img/, vendor/
frontend_tests/ jsdom tests for the JavaScript (optional)
```

## Installation

Requirements: Python 3.10 or newer. PostgreSQL 14+ is optional locally.

### Windows (PowerShell)

```powershell
cd salamanet_ai
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### macOS / Linux

```bash
cd salamanet_ai
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/ . Create an account on the site, or log in at `/admin/` with the superuser.

## Configuration (`.env`)

`config/settings.py` loads `.env` automatically (python-dotenv). Real environment variables take precedence.

| Variable | Purpose | Default |
|---|---|---|
| `DJANGO_SECRET_KEY` | Signing key. **Set a long random value outside local development.** | insecure dev value |
| `DJANGO_DEBUG` | `1` for development, `0` for production | `1` |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames | `127.0.0.1,localhost` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Set `DB_NAME` to switch to PostgreSQL | SQLite |
| `DJANGO_EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Real email for password reset | emails print to the terminal |
| `DJANGO_SSL_REDIRECT`, `DJANGO_BEHIND_PROXY`, `DJANGO_HSTS_SECONDS` | Production-only HTTPS settings (used when `DJANGO_DEBUG=0`) | `1`, `0`, `0` |

Generate a key: `python -c "import secrets; print(secrets.token_urlsafe(64))"`.

### PostgreSQL

Option A, with Docker (starts PostgreSQL only; Django still runs on your machine):

```bash
docker compose up -d db
```

then in `.env`:

```
DB_NAME=salamanet
DB_USER=salamanet
DB_PASSWORD=change-me-local-only
DB_HOST=localhost
DB_PORT=5432
```

Option B, an existing PostgreSQL server: create a database and user, then set the same variables. Then run `python manage.py migrate`.

### Password-reset email

With the default settings, the reset email is **printed in the terminal** running `runserver`. Copy the link from there. Configure the `EMAIL_*` variables for real delivery.

### Optional antivirus (ClamAV)

If `clamscan` is installed and on `PATH`, uploaded files are also checked against ClamAV signatures, and a match is the only way a file is labelled **Malicious**. Without it, every file result says antivirus scanning was not performed.

## Running the tests

```bash
python manage.py test          # 183 Django tests (last run: all passing, SQLite)
```

Front-end logic tests (optional; need Node 18+):

```bash
cd frontend_tests
npm install
npm test                       # renders real pages, then runs 33 jsdom checks
```

These use jsdom, which is **not a real browser**. See the manual checklist below for what still needs human eyes.

### Manual browser checklist (not automated)

1. Open `/` on a phone-width window (about 390 px): the menu collapses, nothing scrolls sideways.
2. Log in and open each sidebar page at phone, tablet and desktop widths.
3. File scanner: drag a `.txt` file in, watch the progress bar, land on the result page. Try an `.exe` and see the error.
4. Dashboard: make a few checks and confirm the charts match the counts. Open the notification bell.
5. Delete an incident and log out: both show a confirmation dialog.
6. Open the browser console on each page and confirm there are no errors.

## Production deployment

```bash
export DJANGO_DEBUG=0 DJANGO_SECRET_KEY=<long-random> DJANGO_ALLOWED_HOSTS=example.com
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py check --deploy
gunicorn config.wsgi        # or any WSGI server; install it yourself
```

With `DJANGO_DEBUG=0`: HTTPS redirect and secure cookies turn on, WhiteNoise serves the collected static files, and custom 404/500 pages are used. If TLS ends at a proxy, set `DJANGO_BEHIND_PROXY=1` and make the proxy send `X-Forwarded-Proto`. Set `DJANGO_HSTS_SECONDS` only once HTTPS is fully working.

## REST API

Base path `/api/v1/`. Authentication: session (browser; CSRF enforced) or HTTP Basic. Rate limit: 120 requests per hour per user. Everything is scoped to the authenticated user.

| Method and path | Purpose |
|---|---|
| `POST /scans/url/` | JSON `{"submitted_url": "https://..."}`. Creates a scan (and an incident if flagged). |
| `POST /scans/messages/` | JSON `{"message_type": "sms\|whatsapp\|email\|social", "subject": "", "content": "..."}` |
| `POST /scans/documents/` | `multipart/form-data` with a `file` field (10 MB, supported types only) |
| `GET /scans/`, `GET /scans/<id>/` | URL scans |
| `GET /messages/`, `GET /documents/` | Message and file analyses |
| `GET, POST /incidents/` | List or create incidents |
| `GET, PATCH, PUT, DELETE /incidents/<id>/` | Incident detail with history events |
| `GET /stats/` | Summary counts and 14-day activity |

Result objects include `verdict`, `score`, `findings`, `risk_level` (`none`, `low`, `medium`, `high`, `critical`) and `risk_label`.

```bash
curl -u alice:PASSWORD -H "Content-Type: application/json" \
  -d '{"submitted_url":"http://bit.ly/login"}' http://127.0.0.1:8000/api/v1/scans/url/

curl -u alice:PASSWORD -F "file=@notes.txt" http://127.0.0.1:8000/api/v1/scans/documents/
```

## Web routes

`/` home, `/dashboard/`, `/scanner/` (URL), `/scanner/messages/`, `/scanner/documents/`, `/scanner/history/`, `/scanner/incidents/`, `/scanner/reports/`, `/education/`, `/accounts/login|register|profile|settings|password_reset|password_change/`, `/admin/`.

## What changed from the previous version (backend)

All existing URL names, models, forms and API routes were kept. Changes:

- **Migration `scanner/0002`:** adds `Incident.source_kind`, `source_id`, `resolved_at`; new `IncidentEvent` table (history); message types now include WhatsApp and social; message verdict is now a choice field; the URL-scan "safe" label now reads "No indicators found". Existing rows remain valid.
- **Bug fix:** message and document rules matched substrings, so "pin" matched inside words like "shopping". Matching is now whole-word.
- **Bug fix:** a bare domain such as `example.com` was silently turned into `http://`, then flagged for lacking HTTPS. It is now assumed to be `https://`.
- **Consistency:** web forms, the API and the dashboard quick check share `scanner/workflow.py`, so every route creates the same records and incidents (the API previously skipped incidents).
- **Incidents:** one automatic incident per flagged source; severity is `high` when the score is 60 or more.
- **API additions:** document upload, scan detail, message and document lists, incident detail/update/delete, stats.
- **Added:** `core.context_processors.shell`, WhiteNoise, email settings, production security settings, custom error handlers, CSV export, improved PDF reports.
- **Removed:** the unused Redis service from `docker-compose.yml`.
- `CSRF_COOKIE_HTTPONLY` stays on. JavaScript reads the CSRF token from the page, not from the cookie.

## Known limitations

- Detection is a small transparent rule set. No machine learning, no reputation feeds, no sandbox. A new or well-made scam can pass every rule.
- URLs are never fetched, so redirects, page content and certificates are not examined.
- Antivirus only works if ClamAV is installed. The default result for a file is "Inconclusive".
- File parsing runs in the web process. For public use, move it to a restricted worker with resource limits. Do not host this for untrusted public uploads as is.
- The extracted text preview (up to 4,000 characters) is stored with the analysis, so do not upload confidential documents during demonstrations.
- Notifications are derived from your open high-severity incidents and recent flagged links. There is no push or email alerting.
- Incidents are personal to each user; there are no teams, roles or assignment.
- The English-language learning content is general guidance and avoids provider-specific phone numbers that change; check official channels.
- Browser-based automated testing was not part of this build (see the manual checklist).

## Security considerations

CSRF protection is on for every form and for session-authenticated API calls. All pages require login except the public site and learning centre. Every query is scoped to the current user. Uploads are extension- and signature-checked, size-limited, processed in a temporary directory and not retained. Executables and archives are rejected. User text is HTML-escaped (message highlighting escapes first, then marks). CSV exports neutralise spreadsheet formula injection. Passwords use Django's validators and hashing. Use HTTPS, a strong `DJANGO_SECRET_KEY` and `DJANGO_DEBUG=0` outside local development, and replace Basic authentication with token or OAuth authentication before exposing the API publicly.

## Troubleshooting

| Problem | Fix |
|---|---|
| `ModuleNotFoundError` | Activate the virtual environment and run `python -m pip install -r requirements.txt` |
| Styles or fonts missing | In production run `collectstatic`; in development make sure `DJANGO_DEBUG=1` |
| `connection failed` / `role does not exist` | Check the `DB_*` values, or clear `DB_NAME` to use SQLite |
| Reset email never arrives | Locally it prints in the terminal; for real email configure `EMAIL_*` |
| Redirect loop on `http://` with `DEBUG=0` | Set `DJANGO_SSL_REDIRECT=0` for plain-HTTP testing only |
| Upload says "does not match the selected file extension" | The file's bytes are not that type, for example a renamed file |
| `DisallowedHost` | Add the hostname to `DJANGO_ALLOWED_HOSTS` |
