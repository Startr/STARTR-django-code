"""A person's account and two-step sign-in, tested inside whichever project installs them.

    manage.py test django_startr.account
"""

import os
import re
import time
from datetime import timedelta
from io import StringIO
from unittest import mock

from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.shortcuts import resolve_url
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode

from django_startr import sealed
from django_startr.account import checks
from django_startr.account import two_step as service
from django_startr.account.models import Authenticator, PasswordTries

PAGE, HOME, LOGIN = reverse("account:two_step"), reverse("account:home"), resolve_url(settings.LOGIN_URL)
INSIDE = resolve_url(settings.LOGIN_REDIRECT_URL)  # any page of the project's that needs a sign-in
WORD = "correct-horse-1"
KEY = mock.patch.dict("os.environ", {"STARTR_SECRETS_KEY": Fernet.generate_key().decode()})


class CodeTest(SimpleTestCase):
    def test_the_codes_are_rfc_6238s(self):
        seed = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # the RFC's own, appendix B, last six digits
        for at, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")):
            self.assertEqual(service.code_at(seed, at // 30), code)

    def test_one_step_of_drift_and_no_more(self):
        seed, now = service.new_seed(), 1_800_000_000
        here = now // 30
        self.assertEqual([service.matching_step(seed, service.code_at(seed, here + d), now) for d in (-2, -1, 0, 1, 2)],
                         [None, here - 1, here, here + 1, None])


@override_settings(STARTR_TWO_STEP=True, STARTR_SECRETS_KEY_ENV="STARTR_SECRETS_KEY", STARTR_SSO_BACKENDS=[])
class TwoStepCase(TestCase):
    def setUp(self):
        KEY.start()
        self.addCleanup(KEY.stop)
        self.user = get_user_model().objects.create_user("isa", password=WORD)
        self.clock = 0

    def password(self, client=None, to=INSIDE, url=LOGIN, word=WORD, name="isa"):
        client = client or Client()
        return client, client.post(url, {"username": name, "password": word, "next": to})

    def set_up(self, user=None):
        self.seed = service.new_seed()
        auth, codes = service.enrol(user or self.user, self.seed, service.code_at(self.seed, int(time.time() // 30) - 1))
        return codes

    def code(self):
        return service.code_at(self.seed, int(time.time() // 30))

    def signed_in(self):
        client, _ = self.password()
        self.assertRedirects(client.post(PAGE, {"do": "code", "code": self.code(), "next": INSIDE}), INSIDE)
        return client


class GateTest(TwoStepCase):
    def test_a_password_alone_opens_nothing(self):
        boss = get_user_model().objects.create_superuser("boss", "boss@example.com", WORD)
        for enrolled in (False, True):
            if enrolled:
                self.set_up(boss)
            for url in (INSIDE, HOME, reverse("admin:index"), reverse("admin:password_change")):
                with self.subTest(url, enrolled=enrolled):
                    client, _ = self.password(name="boss")
                    answer = client.get(url)
                    self.assertEqual(answer.status_code, 302)
                    self.assertIn("/login/", answer["Location"])

    def test_the_admins_own_door_leads_to_the_same_step(self):
        boss = get_user_model().objects.create_superuser("boss", "boss@example.com", WORD)
        self.set_up(boss)
        client, _ = self.password(name="boss", url="/admin/login/", to="/admin/")
        self.assertRedirects(client.get("/admin/", follow=True), f"{PAGE}?next=%2Fadmin%2F")
        self.assertRedirects(client.post(PAGE, {"do": "code", "code": self.code(), "next": "/admin/"}), "/admin/")

    def test_the_walk_from_password_to_page(self):
        self.set_up()
        client, answer = self.password()
        self.assertRedirects(answer, INSIDE, fetch_redirect_response=False)
        answer = client.get(INSIDE, follow=True)
        self.assertEqual(answer.redirect_chain[-1][0], f"{PAGE}?{urlencode({'next': INSIDE})}")
        self.assertNotContains(answer, "Log out")
        self.assertEqual(client.post(PAGE, {"do": "code", "code": "000000"}).status_code, 400)
        self.assertRedirects(client.post(PAGE, {"do": "code", "code": self.code(), "next": INSIDE}), INSIDE)

    def test_next_stays_on_this_site(self):
        self.set_up()
        client, _ = self.password()
        answer = client.post(PAGE, {"do": "code", "code": self.code(), "next": "https://evil.example/"})
        self.assertRedirects(answer, settings.LOGIN_REDIRECT_URL, fetch_redirect_response=False)

    def test_a_code_works_once(self):
        self.set_up()
        code = self.code()
        client, _ = self.password()
        client.post(PAGE, {"do": "code", "code": code})
        other, _ = self.password()
        self.assertEqual(other.post(PAGE, {"do": "code", "code": code}).status_code, 400)

    def test_twelve_hours_then_both_steps_again(self):
        self.set_up()
        client = self.signed_in()
        later = time.time() + service.SIGNED_IN_FOR + 1
        with mock.patch("django_startr.account.two_step.time.time", return_value=later):
            self.assertIn(LOGIN, client.get(INSIDE)["Location"])
        self.assertNotIn("_auth_user_id", client.session)

    def test_a_password_left_waiting_goes_stale(self):
        self.set_up()
        client, _ = self.password()
        with mock.patch("django_startr.account.two_step.time.time", return_value=time.time() + service.HALFWAY_FOR + 1):
            self.assertRedirects(client.get(PAGE), f"{LOGIN}?{urlencode({'next': INSIDE})}", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", client.session)

    def test_a_session_from_before_it_was_switched_on_starts_again(self):
        client = Client()
        with override_settings(STARTR_TWO_STEP=False):
            client.force_login(self.user)
            self.assertEqual(client.get(INSIDE).status_code, 200)
        self.assertIn(LOGIN, client.get(INSIDE)["Location"])

    def test_off_means_off(self):
        with override_settings(STARTR_TWO_STEP=False):
            client, _ = self.password()
            self.assertEqual(client.get(INSIDE).status_code, 200)
            self.assertEqual(client.get(PAGE).status_code, 404)


class SetUpTest(TwoStepCase):
    def test_a_first_sign_in_sets_it_up_and_shows_ten_codes_once(self):
        client, _ = self.password()
        page = client.get(PAGE).content.decode()
        self.seed = re.search(r"secret=([A-Z2-7]{32})", page)[1]
        self.assertEqual(client.post(PAGE, {"do": "setup", "code": "12345"}).status_code, 400)
        self.assertFalse(Authenticator.objects.exists())
        self.assertIn(self.seed, client.get(PAGE).content.decode())  # a reload keeps the key just scanned
        done = client.post(PAGE, {"do": "setup", "code": self.code(), "next": INSIDE}).content.decode()
        codes = re.findall(r"<li>([a-z2-9]{5}-[a-z2-9]{5})</li>", done)
        self.assertEqual(len(set(codes)), 10)
        self.assertEqual(client.get(INSIDE).status_code, 200)
        self.assertNotIn(codes[0], client.get(PAGE).content.decode())

    def test_nothing_readable_is_stored(self):
        codes = self.set_up()
        auth = Authenticator.objects.get()
        kept = auth.seed_ciphertext + "".join(auth.codes.values_list("digest", flat=True))
        for secret in (self.seed, *codes, *(c.replace("-", "") for c in codes)):
            self.assertNotIn(secret, kept)

    def test_a_password_alone_cannot_replace_an_authenticator(self):
        self.set_up()
        mark = Authenticator.objects.get().mark
        client, _ = self.password()
        self.assertNotIn("secret=", client.get(PAGE).content.decode())
        for do in ("setup", "move", "codes"):
            client.post(PAGE, {"do": do, "code": "123456"})
        self.assertEqual(Authenticator.objects.get().mark, mark)


class RecoveryTest(TwoStepCase):
    def test_a_recovery_code_works_once(self):
        code = self.set_up()[0]
        client, _ = self.password()
        self.assertEqual(client.post(PAGE, {"do": "code", "code": f" {code.upper()} "}).status_code, 302)
        self.assertContains(client.get(INSIDE), "You have 9 left")
        other, _ = self.password()
        self.assertEqual(other.post(PAGE, {"do": "code", "code": code}).status_code, 400)

    def test_new_codes_need_a_code_and_end_the_old_ones(self):
        old = self.set_up()
        client = self.signed_in()
        self.assertEqual(client.post(PAGE, {"do": "codes", "code": "000000"}).status_code, 400)
        self.assertEqual(client.post(PAGE, {"do": "codes", "code": old[0]}).status_code, 200)
        self.assertFalse(service.check(self.user, old[1]))
        self.assertEqual(service.codes_left(self.user), 10)

    def test_a_new_phone_signs_the_other_devices_out(self):
        codes = self.set_up()
        client = self.signed_in()
        other, _ = self.password()
        other.post(PAGE, {"do": "code", "code": codes[1]})
        self.assertEqual(other.get(INSIDE).status_code, 200)
        self.assertRedirects(client.post(PAGE, {"do": "move", "code": codes[0]}), PAGE)
        self.seed = re.search(r"secret=([A-Z2-7]{32})", client.get(PAGE).content.decode())[1]
        self.assertContains(client.post(PAGE, {"do": "setup", "code": self.code()}), "recovery-codes")
        self.assertEqual(client.get(INSIDE).status_code, 200)
        self.assertEqual(other.get(INSIDE).status_code, 302)

    def test_the_server_command_resets_a_person_and_ends_their_sessions(self):
        self.set_up()
        client, out = self.signed_in(), StringIO()
        call_command("two_step", "reset", "isa", stdout=out)
        self.assertIn("changepassword isa", out.getvalue())
        self.assertEqual(client.get(INSIDE).status_code, 302)
        call_command("two_step", "list", stdout=out)
        self.assertIn("isa: not set up", out.getvalue())
        with self.assertRaises(CommandError):
            call_command("two_step", "reset", "nobody")


class LockTest(TwoStepCase):
    def test_five_wrong_codes_lock_even_the_right_one(self):
        self.set_up()
        client, _ = self.password()
        for _ in range(5):
            answer = client.post(PAGE, {"do": "code", "code": "000000"})
        self.assertContains(answer, "Wait 5 minutes", status_code=400)
        self.assertContains(client.post(PAGE, {"do": "code", "code": self.code()}), "Wait 5 minutes", status_code=400)
        Authenticator.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(client.post(PAGE, {"do": "code", "code": self.code()}).status_code, 302)
        self.assertEqual(Authenticator.objects.get().tries, 0)

    def test_the_right_code_on_the_fifth_try_is_not_locked_out(self):
        self.set_up()
        client, _ = self.password()
        for _ in range(4):
            client.post(PAGE, {"do": "code", "code": "000000"})
        self.assertEqual(client.post(PAGE, {"do": "code", "code": self.code()}).status_code, 302)
        self.assertEqual(service.wait(self.user), "")

    def test_five_wrong_passwords_lock_the_name_at_both_doors(self):
        for name in ("isa", "nobody-here"):  # the same answer, so it does not say who exists
            for _ in range(5):
                self.password(word="nope", name=name)
            for url in (LOGIN, "/admin/login/"):
                client, answer = self.password(name=name.upper() if url == LOGIN else name, url=url)
                self.assertContains(answer, "Too many wrong tries")
                self.assertNotIn("_auth_user_id", client.session)
        PasswordTries.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        client, answer = self.password()
        self.assertEqual(answer.status_code, 302)

    def test_a_right_password_clears_the_count(self):
        for _ in range(3):
            for _ in range(4):
                self.password(word="nope")
            self.assertEqual(self.password()[1].status_code, 302)


    def test_each_lock_on_codes_is_longer_until_one_is_right(self):
        self.set_up()
        waits = []
        for _ in range(4):
            with self.assertLogs("django_startr.account.two_step", "WARNING"):
                for _ in range(5):
                    service.check(self.user, "000000")
            waits.append(service.wait(self.user))
            Authenticator.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(waits, ["5 minutes", "1 hour", "24 hours", "24 hours"])
        self.assertTrue(service.check(self.user, self.code()))
        for _ in range(5):
            service.check(self.user, "000000")
        self.assertEqual(service.wait(self.user), "5 minutes")

    def test_unlock_clears_the_lock_and_keeps_the_authenticator(self):
        self.set_up()
        for _ in range(5):
            service.check(self.user, "000000")
            self.password(word="nope")
        call_command("two_step", "unlock", "isa", stdout=StringIO())
        client, answer = self.password()
        self.assertEqual(answer.status_code, 302)
        self.assertEqual(client.post(PAGE, {"do": "code", "code": self.code()}).status_code, 302)


class ReviewTest(TwoStepCase):
    """What the security review of 2026-12-23 found, each by the way it was done."""

    def new_seed_from(self, client):
        found = re.search(r"secret=([A-Z2-7]{32})", client.get(PAGE).content.decode())
        return found and found[1]

    def test_a_reset_shuts_out_whoever_waits_with_the_old_password(self):
        self.set_up()
        thief, _ = self.password()
        call_command("two_step", "reset", "isa", stdout=StringIO())
        self.assertEqual(thief.get(PAGE).status_code, 302)
        self.assertEqual(thief.post(PAGE, {"do": "setup", "code": "123456"}).status_code, 302)
        self.assertNotIn("_auth_user_id", self.password()[0].session)
        self.assertFalse(Authenticator.objects.exists())

    def test_leave_to_move_ends_with_the_next_password(self):
        codes = self.set_up()
        self.user.is_staff = True
        self.user.save()
        client = self.signed_in()
        client.post(PAGE, {"do": "move", "code": codes[0]})
        self.assertTrue(self.new_seed_from(client))
        self.password(client, url="/admin/login/", to="/admin/")  # the same browser, no logout between
        self.assertIsNone(self.new_seed_from(client))

    def test_a_password_alone_never_replaces_one_set_up_a_moment_ago(self):
        self.set_up()
        seed, mark = service.new_seed(), Authenticator.objects.get().mark
        code = service.code_at(seed, int(time.time() // 30))
        self.assertIsNone(service.enrol(self.user, seed, code))
        self.assertEqual(Authenticator.objects.get().mark, mark)

    def test_digits_from_another_script_are_only_wrong(self):
        client, _ = self.password()
        client.get(PAGE)
        for odd in ("é", "١٢٣٤٥٦", "１２３４５６", ""):
            self.assertEqual(client.post(PAGE, {"do": "setup", "code": odd}).status_code, 400)

    def test_a_rotated_key_keeps_authenticators_working(self):
        self.set_up()
        new, auth = Fernet.generate_key().decode(), Authenticator.objects.get()
        with mock.patch.dict("os.environ", {"STARTR_SECRETS_KEY": f"{new},{os.environ['STARTR_SECRETS_KEY']}"}):
            Authenticator.objects.update(seed_ciphertext=sealed.rekey(auth.seed_ciphertext))
        with mock.patch.dict("os.environ", {"STARTR_SECRETS_KEY": new}):
            self.assertTrue(service.check(self.user, self.code()))


class CheckTest(SimpleTestCase):
    def test_the_boot_refuses_a_box_that_would_lock_everybody_out(self):
        with override_settings(STARTR_TWO_STEP=True, STARTR_SECRETS_KEY_ENV="NO_SUCH_KEY", MIDDLEWARE=[]):
            self.assertEqual([e.id for e in checks.two_step(None)], ["startr.E010", "startr.E011"])
            with override_settings(STARTR_TWO_STEP=False):
                self.assertEqual(checks.two_step(None), [])

    def test_the_gate_must_come_before_djangos(self):
        with override_settings(STARTR_TWO_STEP=True, STARTR_SECRETS_KEY_ENV="STARTR_SECRETS_KEY"), KEY:
            self.assertEqual(checks.two_step(None), [])
            with override_settings(MIDDLEWARE=[checks.LOGIN_GATE, checks.GATE]):
                self.assertEqual([e.id for e in checks.two_step(None)], ["startr.E011"])


class AccountTest(TwoStepCase):
    def home(self, client=None, **sent):
        client = client or self.client
        return client.post(HOME, sent) if sent else client.get(HOME)

    def setUp(self):
        super().setUp()
        self.set_up()
        self.client = self.signed_in()

    def test_it_holds_everything_and_the_menu_leads_there(self):
        page = self.home().content.decode()
        for part in ("Your name", "Your password", "Two-step sign-in", "Your other devices", f'href="{PAGE}"', f'href="{HOME}"'):
            self.assertIn(part, page)

    def test_a_person_saves_their_name_and_nothing_else(self):
        self.assertRedirects(self.home(do="name", first_name="Isa", last_name="B", is_superuser="on", email="x@example.com"), HOME)
        self.user.refresh_from_db()
        self.assertEqual((self.user.get_full_name(), self.user.is_superuser, self.user.email), ("Isa B", False, ""))

    def test_a_new_password_keeps_this_device_and_ends_the_others(self):
        other, _ = self.password()
        wrong = self.home(do="password", old_password="nope", new_password1="a-Longer-word-9", new_password2="a-Longer-word-9")
        self.assertEqual(wrong.status_code, 400)
        done = self.home(do="password", old_password=WORD, new_password1="a-Longer-word-9", new_password2="a-Longer-word-9")
        self.assertRedirects(done, HOME)
        self.assertEqual(self.home().status_code, 200)
        self.assertRedirects(other.get(PAGE), f"{LOGIN}?{urlencode({'next': INSIDE})}", fetch_redirect_response=False)
        self.assertIn("_auth_user_id", self.password(word="a-Longer-word-9")[0].session)

    def test_guessing_the_old_password_here_locks_as_the_door_does(self):
        for _ in range(5):
            self.home(do="password", old_password="nope", new_password1="a-Longer-word-9", new_password2="a-Longer-word-9")
        answer = self.home(do="password", old_password=WORD, new_password1="a-Longer-word-9", new_password2="a-Longer-word-9")
        self.assertContains(answer, "Too many wrong tries", status_code=400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(WORD))

    def test_sign_out_everywhere_else_spares_this_device_and_other_people(self):
        other, _ = self.password()
        get_user_model().objects.create_user("jo", password=WORD)
        jo, _ = self.password(name="jo")
        self.assertContains(self.home(), "on 1 other device")
        self.assertContains(self.client.post(HOME, {"do": "others"}, follow=True), "signed in only here")
        self.assertNotIn("_auth_user_id", other.session)
        self.assertIn("_auth_user_id", jo.session)

    def test_a_person_from_single_sign_on_skips_our_second_step_and_has_no_password_here(self):
        backend = settings.AUTHENTICATION_BACKENDS[0]
        client = Client()
        client.force_login(self.user, backend=backend)
        self.assertEqual(client.get(HOME).status_code, 302)
        with override_settings(STARTR_SSO_BACKENDS=[backend]):
            client.force_login(self.user, backend=backend)
            page = self.home(client).content.decode()
            self.assertIn("through your organization", page)
            self.assertNotIn('value="password"', page)
            self.assertEqual(self.home(client, do="name", first_name="Isa").status_code, 400)

    def test_it_stands_without_two_step(self):
        with override_settings(STARTR_TWO_STEP=False):
            client, _ = self.password()
            page = self.home(client).content.decode()
        self.assertIn("Your password", page)
        self.assertNotIn(f'href="{PAGE}"', page)
