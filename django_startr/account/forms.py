"""The sign-in forms, each with a lock after five wrong passwords, and a person's own name."""

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from django_startr.account import two_step as service


class _Locks:
    """A try is taken before the password is looked at; a right one gives it back
    (signals.py). The name is counted whether or not anybody has it."""

    def clean(self):
        name = self.cleaned_data.get("username")
        if service.on() and name and self.cleaned_data.get("password") and not service.spend_password(name):
            raise ValidationError("Too many wrong tries. Wait five minutes, then try again.", code="locked")
        return super().clean()


class LoginForm(_Locks, AuthenticationForm):
    pass


class AdminLoginForm(_Locks, AdminAuthenticationForm):
    pass


class NameForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ("first_name", "last_name")
