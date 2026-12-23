"""Until the second step is done, a person is not signed in.

This sits between Django's AuthenticationMiddleware and LoginRequiredMiddleware
and swaps in an anonymous user, so every page fails closed by the rule it
already has: the project's pages, the admin, and the open pages that look at who
is there. Only the second step's own page reads ``request.halfway_user``.
A bearer key carries no session, so an API is untouched.
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import logout
from django.contrib.auth.models import AnonymousUser
from django.shortcuts import redirect, resolve_url
from django.urls import NoReverseMatch, reverse
from django.utils.http import urlencode

from django_startr.account import two_step as service


def _is_a_door(path: str) -> bool:
    try:
        return path in (resolve_url(settings.LOGIN_URL), reverse("admin:login"))
    except NoReverseMatch:
        return path == resolve_url(settings.LOGIN_URL)


class TwoStepMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.halfway_user = None
        if service.on() and request.user.is_authenticated and not service.signed_in(request.session, request.user):
            if not service.halfway(request.session):
                logout(request)  # 12 hours are up, the phone was replaced, or the code never came
            else:
                user, nobody = request.user, AnonymousUser()

                async def auser():
                    return nobody

                request.halfway_user, request.user, request.auser = user, nobody, auser
                if request.method == "GET" and _is_a_door(request.path):
                    return redirect(f"{reverse('account:two_step')}?{urlencode({'next': request.GET.get('next', '')})}")
        return self.get_response(request)
