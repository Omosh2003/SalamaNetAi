from django.urls import path

from . import views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("profile/", views.profile, name="profile"),
    path("settings/", views.account_settings, name="account_settings"),
    path("settings/delete/", views.delete_account, name="delete_account"),
    path("onboarding/", views.onboarding_update, name="onboarding_update"),
    # Overrides the stock route only to record the change in the audit log.
    path("password_change/", views.AuditedPasswordChange.as_view(), name="password_change"),
    path("manage/users/", views.users_list, name="users"),
    path("manage/users/<int:user_id>/role/", views.user_set_role, name="user_set_role"),
    path("manage/users/<int:user_id>/active/", views.user_toggle_active, name="user_toggle_active"),
    path("manage/audit-log/", views.audit_log, name="audit_log"),
]
