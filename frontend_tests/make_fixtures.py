"""Render real pages (as a logged-in user) to HTML files for the jsdom tests.
Run from the project root:  python frontend_tests/make_fixtures.py
Uses a throw-away test database; your data is untouched."""
import os, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.test import Client
from django.test.runner import DiscoverRunner
from django.test.utils import setup_test_environment

setup_test_environment()
runner = DiscoverRunner(verbosity=0)
old = runner.setup_databases()
from django.contrib.auth import get_user_model
get_user_model().objects.create_user("fixture", "fixture@example.com", "Str0ng-Passw0rd!x")
c = Client(); c.login(username="fixture", password="Str0ng-Passw0rd!x")
out = pathlib.Path(__file__).parent / "fixtures"; out.mkdir(exist_ok=True)
pages = {"dashboard": "/dashboard/", "scan": "/scanner/", "message": "/scanner/messages/", "document": "/scanner/documents/", "login": "/accounts/login/"}
for name, url in pages.items():
    html = (Client() if name == "login" else c).get(url).content.decode()
    (out / f"{name}.html").write_text(html, encoding="utf-8")
runner.teardown_databases(old)
print("Fixtures written to", out)
