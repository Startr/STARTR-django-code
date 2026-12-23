"""Two-step sign-in without its key would lock everybody out, so the boot says so."""

from django.conf import settings
from django.core import checks

from django_startr import sealed

GATE = "django_startr.account.middleware.TwoStepMiddleware"
LOGIN_GATE = "django.contrib.auth.middleware.LoginRequiredMiddleware"


@checks.register()
def two_step(app_configs, **kwargs):
    if not getattr(settings, "STARTR_TWO_STEP", False):
        return []
    found = []
    if not sealed.available():
        found.append(checks.Error(
            f"Two-step sign-in is on and {sealed.key_env()} is missing or malformed: nobody could set up their authenticator",
            hint=f"Set {sealed.key_env()} to a Fernet key, or turn two-step sign-in off.", id="startr.E010"))
    order = list(settings.MIDDLEWARE)
    if GATE not in order or (LOGIN_GATE in order and order.index(GATE) > order.index(LOGIN_GATE)):
        found.append(checks.Error("Two-step sign-in is on and its middleware is missing, or comes after the login gate",
                                  hint=f"Put {GATE} straight after AuthenticationMiddleware.", id="startr.E011"))
    return found
