"""Template tags for the navs and the kit, for Django templates and the admin.

    {% load startr_nav %}
    {% startr_nav "dock" %}        the project's nav as a dock (or "tiers")
    {% startr_admin_nav %}         the admin's apps and models as tiers
    {% nav_icon item "--op-in-on:0" %}   one item's icon, extra props optional
    {% startr_style_url %}         the kit's stylesheet, settings.STARTR_STYLE_URL
    {% startr_app_link as app %}   the admin's way back to the app: app.label, app.url
    {% startr_admin_links as links %}   settings.STARTR_ADMIN_LINKS, (label, url) pairs
    {% startr_support_email as email %}   settings.STARTR_SUPPORT_EMAIL, or ""

A Jinja shell gets the same navs from the context processor as
``startr_nav_html("dock")``.
"""

from django import template
from django.conf import settings
from django.templatetags.static import static
from django.utils.safestring import mark_safe
from django.utils.translation import gettext

from ..nav import admin_groups, admin_tail, icon_paths, render_nav

register = template.Library()

DEFAULT_STYLE_URL = "https://startr.style/style.css"


@register.simple_tag
def nav_icon(item, style=""):
    """A 22px stroke icon in currentColor. --h:22px, because the kit sizes every
    svg at 1.2em, which under a small label would shrink it to 12px."""
    extra = f" {style}" if style else ""
    return mark_safe(
        '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" style="--h:22px;{extra}">{icon_paths(item)}</svg>'
    )


@register.simple_tag(takes_context=True)
def startr_nav(context, kind="dock"):
    return render_nav(context.get("request"), kind)


@register.simple_tag(takes_context=True)
def startr_admin_nav(context):
    """Tiers from the admin's own ``available_apps``, permissions already applied."""
    request = context.get("request")
    path = getattr(request, "path", "") or ""
    groups = admin_groups(context.get("available_apps"), path)
    tail = admin_tail(path, groups, title=context.get("title"), subtitle=context.get("subtitle"),
                      obj=context.get("object") or context.get("original"))
    return render_nav(request, "tiers", items=[item for _, members in groups for item in members], groups=groups, tail=tail)


@register.simple_tag
def startr_style_url():
    """The kit's stylesheet. A full URL is used as is; anything else is a static path
    (a project that vendors the kit sets ``STARTR_STYLE_URL = "vendor/startr.style/style.css"``)."""
    url = getattr(settings, "STARTR_STYLE_URL", DEFAULT_STYLE_URL)
    return url if "://" in url or url.startswith("/") else static(url)


@register.simple_tag(takes_context=True)
def startr_app_link(context):
    """The admin header's first link, and the sign-in card's: ``{"label", "url"}``, or None.

    "Back to <STARTR_APP_NAME>", to ``STARTR_APP_URL``, else to the admin
    site's ``site_url`` (Django's "/"). With no name it keeps Django's own
    "View site"; a site that sets ``site_url = None``, and no app URL, gets
    no link at all.
    """
    url = getattr(settings, "STARTR_APP_URL", "") or context.get("site_url")
    if not url:
        return None
    name = getattr(settings, "STARTR_APP_NAME", "")
    label = gettext("Back to %(name)s") % {"name": name} if name else gettext("View site")
    return {"label": label, "url": url}


@register.simple_tag
def startr_admin_links():
    """``STARTR_ADMIN_LINKS``, the project's ``(label, url)`` pairs after the way back, in order.
    A pair with an empty url is left out, so a project can name one only some instances have."""
    return [(label, url) for label, url in getattr(settings, "STARTR_ADMIN_LINKS", ()) or () if url]


@register.simple_tag
def startr_support_email():
    """``STARTR_SUPPORT_EMAIL`` for the sign-in card's help line; "" means no line."""
    return getattr(settings, "STARTR_SUPPORT_EMAIL", "") or ""
