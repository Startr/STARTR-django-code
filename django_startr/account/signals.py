"""A right password starts the walk to the second step."""

import time

from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from django_startr.account import two_step as service


@receiver(user_logged_in, dispatch_uid="startr.account.halfway")
def password_was_right(sender, request, user, **kwargs):
    if service.on() and request is not None:
        for key in (service.PASSED, service.SEED, service.MOVING):
            request.session.pop(key, None)
        request.session[service.HALFWAY] = int(time.time())
        service.forgive_password(user.get_username())
