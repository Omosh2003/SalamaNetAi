"""Creates the two accounts used by browser_e2e_fraud.js in YOUR CURRENT DATABASE (use a throw-away dev database).
Run from the project root:  python frontend_tests/seed_e2e_users.py"""
import os, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.contrib.auth import get_user_model
from accounts import roles
U = get_user_model()
for name, role in (("wanjiru", roles.FINANCE), ("admin1", roles.ADMIN)):
    u, created = U.objects.get_or_create(username=name, defaults={"email": f"{name}@example.com"})
    u.set_password("Str0ng-Passw0rd!x"); u.save(); roles.set_role(u, role)
    print(("created" if created else "updated"), name, role)
