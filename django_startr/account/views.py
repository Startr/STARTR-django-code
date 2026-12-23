"""A person's own pages: ``/accounts/`` and ``/accounts/two-step/``.

The account page holds their name, password, two-step sign-in and other devices,
then the project's own sections (``STARTR_ACCOUNT_SECTIONS``).

The two-step page sets it up, passes it, and looks after it, on one address.

A person who has given the right password but no code arrives as
``request.halfway_user`` (middleware.py). Without an authenticator they set one
up; with one they type its code. Signed in, the same page makes new recovery
codes or moves to a new phone, each against a fresh code.
"""

from __future__ import annotations

import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_not_required, login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
from django.utils.module_loading import import_string
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_http_methods

from django_startr import sealed
from django_startr.account import sessions
from django_startr.account import two_step as service
from django_startr.account.forms import NameForm

try:
    import segno
except ImportError:  # an image older than this code: the page still gives the key to type
    segno = None

WRONG = "That code isn't right. Use the newest one in your app; each works once."
LOCKED = "Too many wrong codes. Wait {}, then try again. If this wasn't you, someone knows your password: change it."


def _next(request) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    ok = url_has_allowed_host_and_scheme(target, {request.get_host()}, require_https=request.is_secure())
    return target if ok else settings.LOGIN_REDIRECT_URL


def _shell(request) -> dict:
    return {"base": getattr(settings, "STARTR_BASE_TEMPLATE", "base.html"), "app": service.app_name()}


def _page(request, step: str, title: str, status: int = 200, **context):
    return render(request, "startr_account/two_step.html", {
        **_shell(request),
        "page_title": title, "step": step, "next": _next(request), "halfway": bool(request.halfway_user), **context,
    }, status=status)


def _setup(request, user, problem: str = ""):
    seed = request.session.get(service.SEED)
    seed = sealed.decrypt(seed) if seed else service.new_seed()
    request.session[service.SEED] = sealed.encrypt(seed)
    address = service.app_address(user, seed)
    picture = mark_safe(segno.make(address, error="m").svg_inline(scale=5, border=4, light="#fff")) if segno else ""
    return _page(request, "setup", "Set up two-step sign-in", 400 if problem else 200, problem=problem, address=address,
                 picture=picture, key=" ".join(seed[i:i + 4] for i in range(0, len(seed), 4)))


def _ask(request, user, problem: str = ""):
    return _page(request, "code", "Enter your code", 400 if problem else 200, problem=problem)


def _yours(request, user, problem: str = ""):
    return _page(request, "yours", "Two-step sign-in", 400 if problem else 200, problem=problem,
                 left=service.codes_left(user))


def _sections(request) -> list[dict]:
    found = (import_string(name)(request) for name in getattr(settings, "STARTR_ACCOUNT_SECTIONS", ()))
    return [section for section in found if section]


def _account(request, status: int = 200, **forms):
    user, on = request.user, service.on()
    elsewhere = service.elsewhere(request.session) or not user.has_usable_password()
    return render(request, "startr_account/account.html", {
        **_shell(request), "page_title": "Your account", "person": user, "elsewhere": elsewhere,
        "name_form": forms.get("name") or NameForm(instance=user),
        "password_form": forms.get("password") or PasswordChangeForm(user),
        "password_open": "password" in forms,
        "two_step": on and not service.elsewhere(request.session), "codes_left": service.codes_left(user) if on else 0,
        "others": sessions.count_others(request), "sections": _sections(request),
    }, status=status)


@login_required
@never_cache
@sensitive_post_parameters()
@require_http_methods(["GET", "POST"])
def home(request):
    do = request.POST.get("do", "") if request.method == "POST" else ""
    elsewhere = service.elsewhere(request.session) or not request.user.has_usable_password()
    if do == "name" and not elsewhere:
        form = NameForm(request.POST, instance=request.user)
        if not form.is_valid():
            return _account(request, 400, name=form)
        form.save()
        messages.info(request, "Your name is saved.")
    elif do == "password" and not elsewhere:
        return _new_password(request)
    elif do == "others":
        ended = sessions.end_others(request)
        messages.info(request, f"Signed out on {ended} other device{'' if ended == 1 else 's'}.")
    elif do:
        return _account(request, 400)
    else:
        return _account(request)
    return redirect("account:home")


def _new_password(request):
    form, name = PasswordChangeForm(request.user, request.POST), request.user.get_username()
    # Guessing the old password here is guessing it at the door, so it costs the same tries.
    if service.on() and not service.spend_password(name):
        form.add_error(None, "Too many wrong tries. Wait five minutes, then try again.")
    if not form.is_valid():
        return _account(request, 400, password=form)
    form.save()
    service.forgive_password(name)
    update_session_auth_hash(request, form.user)
    messages.info(request, "Your password is changed. Your other devices are signed out.")
    return redirect("account:home")


@login_not_required
@never_cache
@sensitive_post_parameters("code")
@require_http_methods(["GET", "POST"])
def two_step(request):
    if not service.on():
        raise Http404
    user = request.halfway_user or (request.user if request.user.is_authenticated else None)
    if user is None:
        return redirect(f"{reverse('login')}?{urlencode({'next': _next(request)})}")
    do = request.POST.get("do", "") if request.method == "POST" else ""
    if do == "leave":
        logout(request)
        return redirect("login")
    moving = time.time() - request.session.get(service.MOVING, 0) <= service.HALFWAY_FOR
    has_one = service.authenticator(user) is not None
    try:
        if moving or not has_one:
            return _enrol(request, user, moving) if do == "setup" else _setup(request, user)
        if request.halfway_user:
            return _pass(request, user) if do == "code" else _ask(request, user)
        return _look_after(request, user, do) if do in ("codes", "move") else _yours(request, user)
    except sealed.SealUnavailable:
        return _page(request, "broken", "Two-step sign-in cannot continue", 503)


def _enrol(request, user, moving: bool):
    kept = request.session.get(service.SEED)
    done = service.enrol(user, sealed.decrypt(kept), request.POST.get("code", ""), replace=moving) if kept else None
    if not done:
        return _setup(request, user, WRONG)
    auth, codes = done
    service.passed(request, auth)
    request.user, request.halfway_user = user, None
    return _page(request, "codes", "Keep these recovery codes", codes=codes)


def _wrong(user) -> str:
    wait = service.wait(user)
    return LOCKED.format(wait) if wait else WRONG


def _pass(request, user):
    given = request.POST.get("code", "")
    before = service.codes_left(user)
    if not service.check(user, given):
        return _ask(request, user, _wrong(user))
    service.passed(request, service.authenticator(user))
    left = service.codes_left(user)
    if left < before:
        messages.info(request, f"You used a recovery code. You have {left} left. "
                               "Make new ones on your account page.")
    return redirect(_next(request))


def _look_after(request, user, do: str):
    if not service.check(user, request.POST.get("code", "")):
        return _yours(request, user, _wrong(user))
    if do == "codes":
        return _page(request, "codes", "Keep these recovery codes", codes=service.new_codes(user))
    request.session[service.MOVING] = int(time.time())
    request.session.pop(service.SEED, None)
    return redirect("account:two_step")
