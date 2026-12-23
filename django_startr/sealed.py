"""A value held in the database, encrypted at rest: a mailbox password, an authenticator's key.

Fernet (AES-128-CBC plus HMAC-SHA256). The key comes from the environment, from
the variable ``STARTR_SECRETS_KEY_ENV`` names (default ``STARTR_SECRETS_KEY``):
one or more Fernet keys, comma separated. The first encrypts and every one
decrypts, so a rotation puts a new key first, re-encrypts with ``rekey``, then
drops the old one. A backup carries the database and never the environment, so
it holds ciphertext only. Nothing here prints, logs or raises with a value or a
key in the message.
"""

from __future__ import annotations

import base64
import os

from django.conf import settings

try:
    from cryptography.fernet import Fernet, InvalidToken, MultiFernet
except ImportError:  # the starter does not require it; a project that seals a value does
    Fernet = MultiFernet = None

    class InvalidToken(Exception):
        pass


class SealUnavailable(RuntimeError):
    """The key is missing or malformed, or a stored value no longer decrypts."""


def key_env() -> str:
    return getattr(settings, "STARTR_SECRETS_KEY_ENV", "STARTR_SECRETS_KEY")


def _fernet() -> MultiFernet:
    if Fernet is None:
        raise SealUnavailable("the cryptography package is not installed, so no secret can be stored or read")
    keys = [key.strip() for key in os.environ.get(key_env(), "").split(",") if key.strip()]
    if not keys:
        raise SealUnavailable(f"{key_env()} is not set, so no secret can be stored or read")
    try:
        return MultiFernet([Fernet(key.encode()) for key in keys])
    except (ValueError, TypeError):
        raise SealUnavailable(f"{key_env()} holds a value that is not a Fernet key") from None


def available() -> bool:
    try:
        _fernet()
    except SealUnavailable:
        return False
    return True


def encrypt(value: str) -> str:
    if not value:
        raise ValueError("an empty secret cannot be stored")
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    fernet = _fernet()
    try:
        return fernet.decrypt(token.encode()).decode()
    except InvalidToken:
        raise SealUnavailable(f"a stored secret does not decrypt with {key_env()}: the key changed or was dropped") from None


def rekey(token: str) -> str:
    """The same value, encrypted under the first key."""
    fernet = _fernet()
    try:
        return fernet.rotate(token.encode()).decode()
    except InvalidToken:
        raise SealUnavailable(f"a stored secret does not decrypt with any key in {key_env()}") from None


def new_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()
