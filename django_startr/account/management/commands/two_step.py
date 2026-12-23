"""Two-step sign-in from the server.

    manage.py two_step list               who has set it up, and how many recovery codes are left
    manage.py two_step unlock USERNAME    too many wrong tries: clear the lock, change nothing else
    manage.py two_step reset USERNAME     a lost phone and no codes: start over, with a new password
    manage.py two_step rekey              after a new key was put first: re-encrypt every authenticator under it

A lock never needs a reset: whoever caused it may know the password. A reset
signs the person out everywhere and removes their password, so nobody who knew
the old one can set up a phone first. Make sure it is really them who asks.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from django_startr import sealed
from django_startr.account import two_step as service


class Command(BaseCommand):
    help = "List who uses two-step sign-in, unlock one person, or start one over."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("list", "unlock", "reset", "rekey"))
        parser.add_argument("username", nargs="?")

    def handle(self, *args, action, username, **options):
        people = get_user_model().objects
        if action == "list":
            for user in people.filter(is_active=True).order_by(get_user_model().USERNAME_FIELD):
                state = f"on, {service.codes_left(user)} recovery codes left" if service.authenticator(user) else "not set up"
                self.stdout.write(f"{user.get_username()}: {state}")
            return
        if action == "rekey":
            try:
                done = service.rekey_all()
            except sealed.SealUnavailable as error:
                raise CommandError(str(error)) from None
            self.stdout.write(f"re-encrypted {done} authenticator(s) under the first key")
            return
        if not username:
            raise CommandError(f"Name the person: manage.py two_step {action} USERNAME")
        user = people.filter(**{get_user_model().USERNAME_FIELD: username}).first()
        if not user:
            raise CommandError(f"Nobody here signs in as {username!r}.")
        if action == "unlock":
            service.unlock(user)
            self.stdout.write(f"{username} can try again. If they did not mistype it themselves, change their password.")
            return
        service.reset(user)
        self.stdout.write(f"{username} is signed out everywhere and has no password. Now give them a new one: "
                          f"manage.py changepassword {username}")
