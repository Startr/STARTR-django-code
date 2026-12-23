"""The app config. At startup it brands the Django admin.

The admin is named after the project: ``STARTR_ADMIN_TITLE``, else
``STARTR_APP_NAME``, else plain "Admin". A title set on the site
(``admin.site.site_header = ...``) or on an AdminSite subclass is left alone.
The look of the admin, its links back to the app, and its sidebar swap for
tiers, belong to ``django_startr.admin_skin``, which sits elsewhere in
INSTALLED_APPS: before ``django.contrib.admin``, where this app goes after it
(see admin_skin/apps.py).
"""
from django.apps import AppConfig, apps
from django.conf import settings

DEFAULT_ADMIN_TITLE = "Admin"


def admin_title():
    """The admin's name: ``STARTR_ADMIN_TITLE``, else ``STARTR_APP_NAME``, else "Admin"."""
    return (getattr(settings, "STARTR_ADMIN_TITLE", "")
            or getattr(settings, "STARTR_APP_NAME", "")
            or DEFAULT_ADMIN_TITLE)


def brand_admin(site, title):
    """Give ``site`` the header and browser title ``title``, unless the project set its own.

    Identity, not equality: an untouched site still holds AdminSite's own lazy
    strings. The check reads through ``admin.site``, which is a LazyObject.
    """
    from django.contrib.admin import AdminSite

    for attr in ("site_header", "site_title"):
        if getattr(site, attr) is getattr(AdminSite, attr):
            setattr(site, attr, title)


class DjangoStartrConfig(AppConfig):
    name = "django_startr"

    def ready(self):
        if apps.is_installed("django.contrib.admin"):
            from django.contrib import admin

            brand_admin(admin.site, admin_title())
