"""Two-step sign-in: a password, then a code from an authenticator app.

- The code is RFC 6238's: six digits, a new one every 30 seconds, one step of
  clock drift either way. A code works once.
- The seed is stored encrypted, (django_startr/sealed.py).
- Ten recovery codes, each good once, kept as keyed digests.
- Five wrong tries lock for five minutes. Codes then lock for an hour, then a day,
  until one is right. A try is spent before it is checked, so many at once
  cannot slip past the limit.
- A signed-in session lasts 12 hours from the second step.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import math
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY
from django.db import transaction
from django.db.models import Case, DateTimeField, F, IntegerField, Value, When
from django.utils import timezone
from django.utils.crypto import salted_hmac

from django_startr import sealed
from django_startr.account.models import Authenticator, PasswordTries, RecoveryCode

log = logging.getLogger(__name__)

STEP = 30
DRIFT = 1
TRIES = 5
SIGNED_IN_FOR = 12 * 60 * 60
HALFWAY_FOR = 10 * 60  # from the password to the code
CODES = 10
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # none that read alike


def on() -> bool:
    return bool(getattr(settings, "STARTR_TWO_STEP", False))


# ---------- The code

def app_name() -> str:
    return getattr(settings, "STARTR_APP_NAME", "") or "This site"


def new_seed() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(seed: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(seed), struct.pack(">Q", step), hashlib.sha1).digest()
    at = digest[-1] & 15
    return f"{(struct.unpack('>I', digest[at:at + 4])[0] & 0x7FFFFFFF) % 1_000_000:06}"


def matching_step(seed: str, code: str, now: float | None = None) -> int | None:
    if not (len(code) == 6 and code.isascii() and code.isdigit()):
        return None
    here = int((time.time() if now is None else now) // STEP)
    found = None
    for step in range(here - DRIFT, here + DRIFT + 1):
        if hmac.compare_digest(code_at(seed, step), code):
            found = step
    return found


def app_address(user, seed: str) -> str:
    """What the QR code says. The label is what the person sees in their app."""
    issuer = f"{app_name()} {getattr(settings, 'STARTR_INSTANCE_LABEL', '')}".strip()
    label = quote(f"{issuer}:{user.get_username()}", safe="")
    return f"otpauth://totp/{label}?{urlencode({'secret': seed, 'issuer': issuer}, quote_via=quote)}"


# ---------- Wrong tries

def spend(row) -> bool:
    """Take one try, or say no when it is locked. The fifth try sets the lock as it is
    taken; a right answer then clears it (forgive)."""
    mine, now = type(row).objects.filter(pk=row.pk), timezone.now()
    mine.filter(locked_until__lte=now).update(tries=0, locked_until=None)
    *early, last = row.LOCKS
    fifth = {"tries__gte": TRIES - 1}
    return bool(mine.filter(locked_until=None).update(
        tries=F("tries") + 1,
        rounds=Case(When(**fifth, rounds__lt=len(early), then=F("rounds") + 1), default=F("rounds"),
                    output_field=IntegerField()),
        locked_until=Case(*(When(**fifth, rounds=n, then=Value(now + lock)) for n, lock in enumerate(early)),
                          When(**fifth, then=Value(now + last)), default=Value(None), output_field=DateTimeField()),
    ))


def forgive(row) -> None:
    type(row).objects.filter(pk=row.pk).update(tries=0, rounds=0, locked_until=None)


def _name_digest(username: str) -> str:
    return salted_hmac("startr.account.name", username.strip().casefold(), algorithm="sha256").hexdigest()


def spend_password(username: str) -> bool:
    PasswordTries.objects.filter(updated_at__lt=timezone.now() - timedelta(days=1)).delete()
    row, _ = PasswordTries.objects.get_or_create(name_digest=_name_digest(username))
    PasswordTries.objects.filter(pk=row.pk).update(updated_at=timezone.now())
    return spend(row)


def forgive_password(username: str) -> None:
    PasswordTries.objects.filter(name_digest=_name_digest(username)).delete()


# ---------- A person's authenticator

def authenticator(user) -> Authenticator | None:
    return Authenticator.objects.filter(user=user).first()


def wait(user) -> str:
    """How long this person's codes stay locked, in words, or ""."""
    auth = authenticator(user)
    left = (auth.locked_until - timezone.now()).total_seconds() if auth and auth.locked_until else 0
    if left <= 0:
        return ""
    minutes = math.ceil(left / 60)
    amount, unit = (minutes, "minute") if minutes < 60 else (math.ceil(minutes / 60), "hour")
    return f"{amount} {unit}{'' if amount == 1 else 's'}"


def _digest(code: str) -> str:
    return salted_hmac("startr.account.recovery", code, algorithm="sha256").hexdigest()


def _tidy(given: str) -> str:
    return "".join(given.split()).replace("-", "").lower()


def _deal(auth: Authenticator) -> list[str]:
    """Ten new recovery codes; the old ones stop working. The only time they can be read."""
    codes = ["".join(secrets.choice(_ALPHABET) for _ in range(10)) for _ in range(CODES)]
    auth.codes.all().delete()
    RecoveryCode.objects.bulk_create(RecoveryCode(authenticator=auth, digest=_digest(code)) for code in codes)
    return [f"{code[:5]}-{code[5:]}" for code in codes]


@transaction.atomic
def enrol(user, seed: str, given: str, *, replace: bool = False) -> tuple[Authenticator, list[str]] | None:
    """Keep this authenticator once a code from it is right. Only a move (replace) may
    take the place of another: a password alone never does."""
    step = matching_step(seed, _tidy(given))
    if step is None:
        return None
    mine = Authenticator.objects.filter(user=user)
    if replace:
        mine.delete()
    elif mine.exists():
        return None
    auth = Authenticator.objects.create(user=user, seed_ciphertext=sealed.encrypt(seed),
                                        mark=secrets.token_urlsafe(32), last_step=step)
    return auth, _deal(auth)


def check(user, given: str) -> bool:
    """A code from the app, or a recovery code. Costs a try unless it is right."""
    auth, given = authenticator(user), _tidy(given)
    if not auth or not spend(auth):
        return False
    if len(given) == 6:
        step = matching_step(sealed.decrypt(auth.seed_ciphertext), given)
        right = step is not None and bool(
            Authenticator.objects.filter(pk=auth.pk, last_step__lt=step).update(last_step=step))
    else:
        right = bool(auth.codes.filter(digest=_digest(given), used_at=None).update(used_at=timezone.now()))
    if right:
        forgive(auth)
    elif wait(user):
        log.warning("two-step sign-in: codes locked for user %s after %s wrong tries", user.pk, TRIES)
    return right


def new_codes(user) -> list[str]:
    with transaction.atomic():
        return _deal(authenticator(user))


def codes_left(user) -> int:
    return RecoveryCode.objects.filter(authenticator__user=user, used_at=None).count()


def unlock(user) -> None:
    """Clear the locks and keep the authenticator."""
    forgive_password(user.get_username())
    Authenticator.objects.filter(user=user).update(tries=0, rounds=0, locked_until=None)


def reset(user) -> bool:
    """A lost phone and no recovery codes. The password goes too: it ends every session,
    a halfway one included, and whoever knew it cannot set up their own phone first."""
    forgive_password(user.get_username())
    user.set_unusable_password()
    user.save(update_fields=["password"])
    return bool(Authenticator.objects.filter(user=user).delete()[0])


@transaction.atomic
def rekey_all() -> int:
    """Every authenticator, re-encrypted under the first key; none, if one of them fails."""
    done = 0
    for auth in Authenticator.objects.all():
        done += Authenticator.objects.filter(pk=auth.pk).update(seed_ciphertext=sealed.rekey(auth.seed_ciphertext))
    return done


# ---------- The session

PASSED, HALFWAY, SEED, MOVING = "two_step", "two_step_from", "two_step_seed", "two_step_moving"


def passed(request, auth: Authenticator) -> None:
    request.session.cycle_key()
    for key in (HALFWAY, SEED, MOVING):
        request.session.pop(key, None)
    request.session[PASSED] = {"mark": auth.mark, "at": int(time.time())}


def elsewhere(session) -> bool:
    """Signed in through a provider that asks for its own second step."""
    return session.get(BACKEND_SESSION_KEY) in getattr(settings, "STARTR_SSO_BACKENDS", ())


def signed_in(session, user) -> bool:
    if elsewhere(session):
        return True
    mine = session.get(PASSED)
    if not mine or time.time() - mine["at"] > SIGNED_IN_FOR:
        return False
    auth = authenticator(user)
    return bool(auth and hmac.compare_digest(auth.mark, mine["mark"]))


def halfway(session) -> bool:
    """The password was right moments ago, and the second step is still to come."""
    return PASSED not in session and time.time() - session.get(HALFWAY, 0) <= HALFWAY_FOR
