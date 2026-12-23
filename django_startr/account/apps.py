from django.apps import AppConfig, apps


class AccountConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "django_startr.account"
    label = "startr_account"
    verbose_name = "Accounts"

    def ready(self):
        from django_startr.account import checks, signals  # noqa: F401

        if apps.is_installed("django.contrib.admin"):
            from django.contrib import admin

            from django_startr.account.forms import AdminLoginForm

            # The admin's door gets the same lock, unless the project gave it a form of its own.
            if admin.site.login_form is None:
                admin.site.login_form = AdminLoginForm
