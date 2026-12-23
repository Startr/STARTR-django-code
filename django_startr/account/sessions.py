"""A person's other signed-in devices. Counted and ended where sessions live in the database; elsewhere, not offered."""

from importlib import import_module

from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.utils import timezone


def _others(request):
    store = import_module(settings.SESSION_ENGINE).SessionStore
    if not hasattr(store, "get_model_class"):
        return None
    rows = store.get_model_class().objects.filter(expire_date__gt=timezone.now()).exclude(
        session_key=request.session.session_key)
    return [row.pk for row in rows.iterator() if row.get_decoded().get(SESSION_KEY) == str(request.user.pk)]


def count_others(request) -> int | None:
    found = _others(request)
    return None if found is None else len(found)


def end_others(request) -> int:
    found = _others(request) or []
    import_module(settings.SESSION_ENGINE).SessionStore.get_model_class().objects.filter(pk__in=found).delete()
    return len(found)
