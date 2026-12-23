"""What two-step sign-in keeps: a person's authenticator, their recovery codes, and wrong tries."""

from datetime import timedelta

from django.conf import settings
from django.db import models


class Tries(models.Model):
    """Wrong tries at one thing, and the lock they earn (two_step.py spend)."""

    tries = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    rounds = models.PositiveSmallIntegerField(default=0)  # locks in a row; a right answer clears them

    class Meta:
        abstract = True


class Authenticator(Tries):
    """One authenticator app per person. The row exists only once a code from it was right."""

    # Whoever types codes already knows the password, so each lock is longer than the last.
    LOCKS = (timedelta(minutes=5), timedelta(hours=1), timedelta(days=1))

    user = models.OneToOneField(settings.AUTH_USER_MODEL, models.CASCADE, related_name="authenticator")
    seed_ciphertext = models.TextField()
    # The session that passed the second step holds this mark, so replacing or
    # removing the authenticator ends every session that used the old one.
    mark = models.CharField(max_length=43)
    last_step = models.BigIntegerField(default=0)  # a code works once
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Authenticator of {self.user}"


class RecoveryCode(models.Model):
    authenticator = models.ForeignKey(Authenticator, models.CASCADE, related_name="codes")
    digest = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)


class PasswordTries(Tries):
    """Wrong passwords for one login name, known or not, so a lock never says which names exist."""

    # Always short: anybody can type a wrong password for a name they know.
    LOCKS = (timedelta(minutes=5),)

    name_digest = models.CharField(max_length=64, unique=True)
    updated_at = models.DateTimeField(auto_now=True)
