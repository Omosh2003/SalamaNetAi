from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client, TestCase
from django.urls import reverse

from scanner.models import Incident

from . import roles
from .models import AuditLog, UserProfile

User = get_user_model()
PW = "Str0ng-Passw0rd!x"


def user(name, role=roles.STANDARD, **kw):
    u = User.objects.create_user(username=name, password=PW, email=f"{name}@example.com", **kw)
    roles.set_role(u, role)
    return u


def client_for(u):
    c = Client()
    assert c.login(username=u.username, password=PW)
    return c


class RoleDefinitionTests(TestCase):
    def test_four_groups_exist_with_expected_permissions(self):
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), set(roles.ROLES))
        perms = lambda name: set(Group.objects.get(name=name).permissions.values_list("content_type__app_label", "codename"))
        self.assertEqual(perms(roles.STANDARD), set())
        self.assertEqual(perms(roles.SECURITY), {("scanner", "view_all_incidents")})
        fin = perms(roles.FINANCE)
        self.assertIn(("transactions", "import_transactions"), fin)
        self.assertIn(("transactions", "manage_alerts"), fin)
        self.assertNotIn(("accounts", "manage_users"), fin)
        self.assertNotIn(("transactions", "view_all_transactions"), fin)
        adm = perms(roles.ADMIN)
        self.assertTrue({("accounts", "manage_users"), ("accounts", "view_auditlog"), ("transactions", "view_all_transactions"), ("scanner", "delete_incident")} <= adm)

    def test_new_users_are_standard_users_with_a_profile(self):
        u = User.objects.create_user("fresh", password=PW)
        self.assertEqual(roles.get_role(u), roles.STANDARD)
        self.assertTrue(UserProfile.objects.filter(user=u).exists())

    def test_registration_creates_standard_user(self):
        Client().post(reverse("register"), {"username": "reg", "email": "reg@example.com", "password1": PW, "password2": PW})
        self.assertEqual(roles.get_role(User.objects.get(username="reg")), roles.STANDARD)

    def test_set_role_keeps_exactly_one_role(self):
        u = user("r1")
        roles.set_role(u, roles.FINANCE)
        roles.set_role(u, roles.SECURITY)
        self.assertEqual(list(u.groups.values_list("name", flat=True)), [roles.SECURITY])
        with self.assertRaises(ValueError):
            roles.set_role(u, "Wizard")

    def test_superuser_is_administrator(self):
        s = User.objects.create_superuser("root", "r@example.com", PW)
        self.assertEqual(roles.get_role(s), roles.ADMIN)

    def test_ensure_roles_is_idempotent(self):
        roles.ensure_roles(); roles.ensure_roles()
        self.assertEqual(Group.objects.count(), 4)


class UserManagementTests(TestCase):
    def setUp(self):
        self.admin = user("boss", roles.ADMIN)
        self.std = user("std")
        self.ac, self.sc = client_for(self.admin), client_for(self.std)

    def test_only_administrators_open_user_management_and_audit_log(self):
        for name in ("users", "audit_log"):
            self.assertEqual(self.ac.get(reverse(name)).status_code, 200, name)
            r = self.sc.get(reverse(name))
            self.assertEqual(r.status_code, 403, name)
            self.assertContains(r, "not part of your role", status_code=403)
        r = Client().get(reverse("users"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r["Location"])

    def test_admin_changes_role_and_it_is_audited(self):
        r = self.ac.post(reverse("user_set_role", args=[self.std.pk]), {"role": roles.FINANCE})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(roles.get_role(User.objects.get(pk=self.std.pk)), roles.FINANCE)
        e = AuditLog.objects.get(action="role_change")
        self.assertEqual(e.actor_name, "boss")
        self.assertIn("Standard User to Financial Analyst", e.detail)

    def test_non_admin_cannot_change_roles(self):
        r = self.sc.post(reverse("user_set_role", args=[self.std.pk]), {"role": roles.ADMIN})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(roles.get_role(User.objects.get(pk=self.std.pk)), roles.STANDARD)

    def test_cannot_change_own_role_or_demote_last_admin(self):
        self.ac.post(reverse("user_set_role", args=[self.admin.pk]), {"role": roles.STANDARD})
        self.assertEqual(roles.get_role(User.objects.get(pk=self.admin.pk)), roles.ADMIN)
        second = user("second", roles.ADMIN)
        c2 = client_for(second)
        c2.post(reverse("user_set_role", args=[self.admin.pk]), {"role": roles.STANDARD})   # fine: another admin remains
        self.assertEqual(roles.get_role(User.objects.get(pk=self.admin.pk)), roles.STANDARD)
        c2.post(reverse("user_set_role", args=[second.pk]), {"role": roles.STANDARD})        # self change blocked
        self.assertEqual(roles.get_role(User.objects.get(pk=second.pk)), roles.ADMIN)

    def test_invalid_role_rejected(self):
        self.ac.post(reverse("user_set_role", args=[self.std.pk]), {"role": "Root"})
        self.assertEqual(roles.get_role(User.objects.get(pk=self.std.pk)), roles.STANDARD)

    def test_deactivate_blocks_login_and_is_reversible(self):
        self.ac.post(reverse("user_toggle_active", args=[self.std.pk]))
        self.assertFalse(User.objects.get(pk=self.std.pk).is_active)
        self.assertFalse(Client().login(username="std", password=PW))
        self.ac.post(reverse("user_toggle_active", args=[self.std.pk]))
        self.assertTrue(Client().login(username="std", password=PW))
        self.assertEqual(set(AuditLog.objects.values_list("action", flat=True)) & {"user_deactivated", "user_activated"}, {"user_deactivated", "user_activated"})

    def test_cannot_deactivate_self(self):
        self.ac.post(reverse("user_toggle_active", args=[self.admin.pk]))
        self.assertTrue(User.objects.get(pk=self.admin.pk).is_active)

    def test_user_list_search_and_role_filter(self):
        user("finn", roles.FINANCE)
        r = self.ac.get(reverse("users") + "?q=finn")
        self.assertEqual([u.username for u in r.context["page_obj"]], ["finn"])
        r = self.ac.get(reverse("users") + "?role=" + roles.FINANCE)
        self.assertEqual([u.username for u in r.context["page_obj"]], ["finn"])
        self.assertEqual(self.ac.get(reverse("users") + "?role=bogus").status_code, 200)

    def test_sole_administrator_cannot_delete_own_account(self):
        r = self.ac.post(reverse("delete_account"), {"password": PW})
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())


class AuditLogTests(TestCase):
    def test_login_logout_and_failed_login_are_recorded(self):
        user("aud")
        c = Client()
        c.post(reverse("login"), {"username": "aud", "password": "wrong"})
        c.post(reverse("login"), {"username": "aud", "password": PW})
        c.post(reverse("logout"))
        actions = list(AuditLog.objects.values_list("action", flat=True))
        for a in ("login_failed", "login", "logout"):
            self.assertIn(a, actions)
        failed = AuditLog.objects.get(action="login_failed")
        self.assertNotIn("wrong", failed.detail)   # the password is never logged
        self.assertIn("aud", failed.detail)

    def test_password_change_and_profile_update_are_recorded(self):
        u = user("pw"); c = client_for(u)
        c.post(reverse("password_change"), {"old_password": PW, "new_password1": "An0ther-Str0ng-Pw!!", "new_password2": "An0ther-Str0ng-Pw!!"})
        c.post(reverse("profile"), {"first_name": "P", "last_name": "W", "email": "pw@example.com"})
        actions = set(AuditLog.objects.filter(actor=u).values_list("action", flat=True))
        self.assertTrue({"password_change", "profile_update"} <= actions)

    def test_audit_log_search_filter_and_readonly_admin(self):
        a = user("ad", roles.ADMIN); c = client_for(a)
        r = c.get(reverse("audit_log") + "?action=login")
        self.assertTrue(all(e.action == "login" for e in r.context["page_obj"]))
        self.assertContains(c.get(reverse("audit_log") + "?q=zzzzqqq"), "No entries match")
        entry = AuditLog.objects.first()
        from django.contrib import admin
        ma = admin.site._registry[AuditLog]
        self.assertFalse(ma.has_change_permission(None)); self.assertFalse(ma.has_add_permission(None)); self.assertFalse(ma.has_delete_permission(None))
        self.assertIsNotNone(entry)

    def test_audit_entries_survive_user_deletion_with_name(self):
        u = user("gone"); client_for(u)
        u.delete()
        self.assertTrue(AuditLog.objects.filter(actor_name="gone", action="login").exists())


class OnboardingTests(TestCase):
    def test_onboarding_flags_are_saved_per_user(self):
        u = user("ob"); c = client_for(u)
        self.assertFalse(u.profile.welcome_seen)
        self.assertEqual(c.post(reverse("onboarding_update"), {"what": "welcome"}).status_code, 200)
        self.assertEqual(c.post(reverse("onboarding_update"), {"what": "checklist"}).status_code, 200)
        u.profile.refresh_from_db()
        self.assertTrue(u.profile.welcome_seen and u.profile.checklist_dismissed)
        self.assertEqual(c.post(reverse("onboarding_update"), {"what": "x"}).status_code, 400)
        self.assertEqual(c.get(reverse("onboarding_update")).status_code, 405)


class IncidentVisibilityTests(TestCase):
    def setUp(self):
        self.owner = user("owner")
        self.analyst = user("sec", roles.SECURITY)
        self.admin = user("adm", roles.ADMIN)
        self.other = user("other")
        self.inc = Incident.objects.create(user=self.owner, title="Phish at HR", severity="high")

    def test_standard_user_cannot_see_others_incidents(self):
        c = client_for(self.other)
        self.assertEqual(c.get(reverse("incident_detail", args=[self.inc.pk])).status_code, 404)
        self.assertNotContains(c.get(reverse("incidents") + "?scope=all"), "Phish at HR")

    def test_security_analyst_can_view_and_update_but_not_delete(self):
        c = client_for(self.analyst)
        self.assertContains(c.get(reverse("incidents") + "?scope=all"), "Phish at HR")
        self.assertNotContains(c.get(reverse("incidents")), "Phish at HR")   # default view is their own
        self.assertEqual(c.get(reverse("incident_detail", args=[self.inc.pk])).status_code, 200)
        c.post(reverse("incident_update", args=[self.inc.pk]), {"title": self.inc.title, "description": "", "severity": "high", "status": "investigating"})
        self.inc.refresh_from_db(); self.assertEqual(self.inc.status, "investigating")
        self.assertEqual(c.post(reverse("incident_delete", args=[self.inc.pk])).status_code, 403)
        self.assertTrue(Incident.objects.filter(pk=self.inc.pk).exists())

    def test_administrator_can_delete_and_it_is_audited(self):
        c = client_for(self.admin)
        c.post(reverse("incident_delete", args=[self.inc.pk]))
        self.assertFalse(Incident.objects.filter(pk=self.inc.pk).exists())
        self.assertTrue(AuditLog.objects.filter(action="incident_delete", actor=self.admin).exists())

    def test_owner_can_still_delete_own(self):
        c = client_for(self.owner)
        c.post(reverse("incident_delete", args=[self.inc.pk]))
        self.assertFalse(Incident.objects.filter(pk=self.inc.pk).exists())

    def test_scope_toggle_only_shown_to_roles_that_have_it(self):
        self.assertContains(client_for(self.analyst).get(reverse("incidents")), "All incidents")
        self.assertNotContains(client_for(self.other).get(reverse("incidents")), "All incidents")
