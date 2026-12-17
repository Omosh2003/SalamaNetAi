<div align="center">

# SalamaNet AI

### Protecting People. Securing Digital Futures.

**An AI-assisted cybersecurity and financial-fraud intelligence platform designed to help users identify digital threats, manage security incidents, and review potentially suspicious transactions.**

[![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2-092E20?logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Django REST Framework](https://img.shields.io/badge/API-Django%20REST%20Framework-red)](https://www.django-rest-framework.org/)
[![Bootstrap](https://img.shields.io/badge/UI-Bootstrap%205-7952B3?logo=bootstrap&logoColor=white)](https://getbootstrap.com/)
[![Status](https://img.shields.io/badge/Status-Active%20Development-orange)]()

</div>

---

## Overview

SalamaNet AI is a web-based security platform that brings several digital-safety and fraud-monitoring workflows together in one application. It is being developed with **Python and Django**, with a browser-based interface and supporting API functionality.

The project is intended to help users:

- Review URLs and messages for potential security risks.
- Scan supported documents for suspicious or potentially harmful content.
- Record, review, and manage security incidents.
- Import transaction data and identify records that may require further fraud review.
- View alerts, reports, and analytics that support security awareness and investigation.

SalamaNet AI is an evolving project. Detection results should be treated as decision-support information and reviewed by a person; the platform should not be treated as a guarantee that content or transactions are safe.

## Core capabilities

### 1. Digital threat scanning

- URL scanning workflows.
- Message scanning workflows.
- Document scanning workflows for supported file types.
- Scan history and detailed result views.
- Risk-oriented results and guidance.

### 2. Security incident management

- Incident recording and review.
- Incident history and status workflows.
- Detailed incident views.
- Reporting functionality to support review and follow-up.

### 3. Financial transaction intelligence

- CSV and Excel transaction-data import workflows.
- Import review and field-mapping steps.
- Transaction-level risk classification, including **Normal**, **Suspicious**, and **High-Risk** categories.
- Fraud alerts and alert-detail views.
- Transaction analytics and reporting.

Risk classifications are indicators for further review, not definitive findings of fraud.

### 4. User, access, and audit workflows

- User accounts and profile functionality.
- Role-aware access and permissions.
- Administrative user management.
- Audit-log functionality.

### 5. API and reporting

- Django REST Framework-based API components.
- Reporting and analytics views.
- Data import and review workflows.

### 6. Subscription and payment workflows

The application includes subscription and billing functionality. The current plan structure is:

| Plan | Monthly | Annual |
|---|---:|---:|
| Starter | KSh 650 | KSh 6,500 |
| Professional | KSh 1,500 | KSh 15,000 |
| Enterprise | KSh 2,000 | KSh 20,000 |

The subscription model includes a 90-day trial for ordinary users and a founder-access workflow managed by an administrator. Premium access is restricted after a trial expires unless the user chooses an eligible paid plan. No automatic charge should be made without the user's authorization.

**Payment integration status:** M-Pesa Daraja integration is under development and has been tested in the Daraja sandbox. Production payment processing must not be assumed to be active. PayPal and bank transfer are planned options and should be treated as coming soon until implemented and verified.

## Technology stack

| Area | Technologies |
|---|---|
| Backend | Python, Django |
| API | Django REST Framework |
| Database | SQLite for local development |
| Frontend | HTML, CSS, JavaScript, Bootstrap 5 |
| Data processing | Pandas, NumPy |
| Charts and visualization | Chart.js, Matplotlib |
| Document handling | pypdf, python-docx, openpyxl |
| Image handling | Pillow |
| Payments | Safaricom Daraja API sandbox integration |
| Testing | Django automated test framework |

The stack may evolve as development progresses. Check the project dependency file for the current package list.

## Project structure

The repository is organized as a Django project with feature-focused applications. The principal areas include:

```text
SalamaNetAi/
├── accounts/       # User accounts, roles, profiles and audit features
├── api/            # API components
├── config/         # Django project configuration
├── core/           # Core pages and dashboard
├── education/      # Security education content
├── payments/       # Plans, subscriptions and payment workflows
├── scanner/        # URL, message, document and incident workflows
├── transactions/   # Transaction imports, risk analysis and alerts
├── sample_data/    # Synthetic transaction datasets and generator
├── static/         # CSS, JavaScript, images and vendor assets
├── templates/      # Django HTML templates
├── manage.py
└── requirements.txt
```

Some folders or files may differ as the project develops.

## Getting started

These instructions describe a local development setup on Windows using PowerShell.

### Prerequisites

- Python installed on your computer.
- Git.
- A terminal such as PowerShell.
- Internet access to install Python dependencies.

### 1. Clone the repository

```powershell
git clone https://github.com/Omosh2003/SalamaNetAi.git
cd SalamaNetAi
```

### 2. Create and activate a virtual environment

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, use an appropriately configured execution policy for your environment, or activate the environment using Command Prompt:

```cmd
venv\Scripts\activate.bat
```

### 3. Install dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Keep secrets and environment-specific settings outside source control. Configure the Django secret key, database settings, allowed hosts, and any payment-provider credentials using the environment-variable names expected by the project's settings.

For local development:

- Use a strong, private Django secret key.
- Keep payment credentials and Daraja passkeys private.
- Use sandbox credentials when testing the M-Pesa integration.
- Configure a valid HTTPS callback URL before testing callback delivery.
- Never commit `.env` files or real credentials to Git.

Do not copy production credentials into example files, issue reports, screenshots, or documentation.

### 5. Apply database migrations

```powershell
python manage.py migrate
```

### 6. Create an administrator account

```powershell
python manage.py createsuperuser
```

Follow the prompts to create the account.

### 7. Run Django system checks

```powershell
python manage.py check
```

### 8. Start the development server

```powershell
python manage.py runserver
```

Open the local development address shown by Django, usually:

```text
http://127.0.0.1:8000/
```

The Django admin site is usually available at:

```text
http://127.0.0.1:8000/admin/
```

These are local development addresses, not public production URLs.

## Testing

Run the project's automated Django tests with:

```powershell
python manage.py test
```

To run tests for an individual application, use the relevant app label, for example:

```powershell
python manage.py test payments
python manage.py test scanner
python manage.py test transactions
```

Run system checks after making configuration or code changes:

```powershell
python manage.py check
```

Test coverage and supported test cases may change as development continues.

## Sample transaction data

The `sample_data/` directory contains synthetic transaction data and a generator script for development and demonstration purposes.

These datasets are intended for testing workflows. They should not be represented as real customer, bank, SACCO, or mobile-money records.

## Security and responsible use

Security is a core concern of this project.

- Do not upload passwords, API keys, Django secret keys, M-Pesa consumer secrets, passkeys, or other credentials.
- Do not commit local databases or private customer information.
- Use synthetic or properly anonymized data for demonstrations and testing.
- Validate uploaded files and user-supplied input.
- Review scan results and transaction alerts before taking action.
- Do not use the platform to access, test, or analyze systems or data without authorization.
- Before production deployment, review Django's deployment checklist, HTTPS configuration, logging, access controls, backups, and payment callback security.

If you discover a security issue, do not publish exploit details or sensitive data in a public issue. Contact the project maintainer privately.

## Development status

SalamaNet AI is under active development. Features, interfaces, integrations, and security controls may change between versions.

The repository is primarily intended to document and demonstrate the project's development. A successful local setup does not imply that the application is production-ready or independently security-audited.

## Roadmap

Potential areas of continued development include:

- Improving scanning workflows and detection quality.
- Expanding security education resources.
- Strengthening incident-management and audit capabilities.
- Improving transaction analytics and fraud-review workflows.
- Completing and hardening payment integration.
- Expanding automated tests and deployment documentation.
- Preparing production deployment and operational monitoring.

## Contributing

Suggestions, bug reports, and improvements are welcome.

When reporting an issue, include:

1. A clear description of the problem.
2. Steps to reproduce it.
3. The expected and actual behaviour.
4. Relevant error messages with secrets and personal information removed.
5. Your environment details, where relevant.

For code contributions, create a focused branch, make and test your changes, and submit a pull request with a clear explanation.

## Project information

**Project:** SalamaNet AI  
**Tagline:** Protecting People. Securing Digital Futures.  
**Repository:** [github.com/Omosh2003/SalamaNetAi](https://github.com/Omosh2003/SalamaNetAi)  
**Primary language:** Python  
**Framework:** Django

---

<div align="center">

**SalamaNet AI**

*Protecting People. Securing Digital Futures.*

</div>
