# SalamaNet AI: handover notes (work in progress)

Written honestly so you can pick this up. **This is not the finished, fully verified product.** Read "Not done" first.

## How to run
See `README.md` (Windows PowerShell and Linux/macOS commands). Short version:
```
python -m venv .venv && .venv\Scripts\Activate.ps1      # Windows  (Linux/macOS: source .venv/bin/activate)
python -m pip install -r requirements.txt
copy .env.example .env                                   # Linux/macOS: cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Give someone the Financial Analyst role at Administration > Users and roles (log in as the superuser), then log in as them and import `sample_data/synthetic_transactions.csv`.

## What exists and was tested
| Area | State | Evidence |
|---|---|---|
| Link / message / file scanners, incidents, history, reports, learning centre (14 topics), accounts | Built | 183 Django tests pass (SQLite) |
| Roles (4), enforced permissions, audit log, user management, onboarding | Built | Django tests (accounts) |
| Financial fraud: models + constraints, CSV/XLSX import (Pandas), detection engine (Pandas/NumPy), alerts, analytics, Matplotlib PDF, CSV export, detection settings | Built | Django tests incl. end-to-end upload > detect > alerts > analytics > export; synthetic dataset: 300 imported, 6 rejected, 0 of 286 ordinary rows flagged, planted anomalies flagged |
| Fraud screens (transactions, import wizard, alerts, analytics, settings) + purple light/dark theme | Built | Real browser run (headless Chrome 131): 13/13 steps passed, 0 console errors, 0 failed requests; screenshots reviewed |
| REST API for the above | Built | Django API tests |

## Not done / not verified (please treat as open)
1. **README** is only partly updated (sections marked NEW are current). No formal acceptance report or feature-audit table has been written.
2. **PostgreSQL** was tested on an earlier version only. The newer migrations (accounts 0001, scanner 0003, transactions 0001) have **not** been run on PostgreSQL. Run `python manage.py migrate` and the tests against it.
3. **Browser coverage is partial.** Fraud flow and the cyber pages were seen in desktop light mode (and phone width for a couple of pages). **Not checked:** tablet widths, dark mode on the fraud screens, every screen on a phone, keyboard-only navigation, a screen reader, colour contrast of the new purple theme (the old green theme was measured; the purple one was not).
4. `check --deploy`, a deliberate security review, ClamAV scanning and real SMTP email were **not** re-tested on this version.
5. `frontend_tests/jsdom_tests.js` was **not** re-run after the redesign and may need updating. `frontend_tests/browser_e2e_fraud.js` is the real-browser script (needs `npm install` there and a running server).
6. Older scanner API list endpoints are not paginated (new ones are). `Pricing/Checkout` from your v4 prototype were intentionally **not** built.
7. Detection defaults (thresholds, points) are sensible starting values, **not validated on real data**. The score is a rule tally, not a probability. Nothing runs in real time: transactions are analysed when imported or saved.
8. Matplotlib is used for the PDF report charts only; the web pages use Chart.js.

## Decisions I made (change freely)
- Your uploaded v4 React frontend was **not** integrated: we agreed to keep Django templates and reuse v4's purple look, sidebar grouping, KPI cards, theme toggle and collapsible sidebar.
- Financial data is **per user**: a Financial Analyst sees only their own; Administrators can view (not edit) all.
- Imports keep the uploaded file only until you confirm or cancel (then it is deleted).
- Throttling: scans 120/h, uploads 60/h, everything else 3000/h.

## Useful commands
```
python manage.py test                       # all Django tests
python manage.py cleanup_imports            # delete abandoned temporary uploads (schedule daily)
python sample_data/generate_synthetic_dataset.py   # recreate the practice data
cd frontend_tests && npm install && BASE=http://127.0.0.1:8000 node browser_e2e_fraud.js   # after `python frontend_tests/seed_e2e_users.py` and a running server
```
