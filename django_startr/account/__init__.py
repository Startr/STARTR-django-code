"""A person's own account: name, password, two-step sign-in, other devices, and the project's own parts.

    INSTALLED_APPS += ["django_startr.account"]
    MIDDLEWARE: "django_startr.account.middleware.TwoStepMiddleware", straight after AuthenticationMiddleware
    TEMPLATES (Jinja2) DIRS += [django_startr.account.TEMPLATES]
    urls: path("accounts/", include("django_startr.account.urls"))
    the project's LoginView: form_class = django_startr.account.forms.LoginForm

Settings, all optional:

``STARTR_TWO_STEP``          True asks everyone for a second step (two_step.py). Default False.
``STARTR_SECRETS_KEY_ENV``   the variable that holds the key for stored secrets (django_startr/sealed.py)
``STARTR_INSTANCE_LABEL``    tells two installs apart in a person's authenticator app
``STARTR_SSO_BACKENDS``      dotted auth backends whose sign-ins bring their own second step
``STARTR_ACCOUNT_SECTIONS``  dotted callables, each ``f(request)`` giving ``{"title", "template", ...}``
                             or None: the project's own parts of the page, such as calendars

Needs Django 5.1 (LoginRequiredMiddleware), and ``segno`` for the QR code.
"""

from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / "jinja2"
