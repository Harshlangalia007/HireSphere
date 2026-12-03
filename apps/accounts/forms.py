"""Authentication and registration forms for HireSphere."""

from django import forms
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    ReadOnlyPasswordHashField,
)
from django.core.exceptions import ValidationError

from apps.accounts.models import User


class CandidateRegistrationForm(forms.Form):
    """Form for registering a new single-role CANDIDATE account."""

    full_name = forms.CharField(
        label="Full Name",
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Aarav Patel", "autofocus": True}
        ),
    )
    email = forms.EmailField(
        label="Email Address",
        max_length=255,
        widget=forms.EmailInput(
            attrs={"class": "form-control", "placeholder": "you@example.com"}
        ),
    )
    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"class": "form-control", "autocomplete": "new-password"}
        ),
        help_text=password_validation.password_validators_help_text_html(),
    )
    password2 = forms.CharField(
        label="Confirm Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"class": "form-control", "autocomplete": "new-password"}
        ),
    )

    def clean_full_name(self):
        full_name = self.cleaned_data.get("full_name", "").strip()
        if not full_name:
            raise ValidationError("Full name is required.")
        return full_name

    def clean_email(self):
        email = self.cleaned_data.get("email", "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two password fields did not match.")
            return cleaned_data

        if password1:
            temp_user = User(
                email=cleaned_data.get("email", ""),
                account_role=User.AccountRole.CANDIDATE,
            )
            try:
                password_validation.validate_password(password1, user=temp_user)
            except ValidationError as exc:
                self.add_error("password1", exc)

        return cleaned_data


class EmailAuthenticationForm(AuthenticationForm):
    """Login form using normalized email and account_status checks."""

    username = forms.EmailField(
        label="Email Address",
        max_length=255,
        widget=forms.EmailInput(
            attrs={
                "class": "form-control",
                "placeholder": "you@example.com",
                "autofocus": True,
                "autocomplete": "email",
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"class": "form-control", "autocomplete": "current-password"}
        ),
    )

    error_messages = {
        "invalid_login": "Please enter a correct email and password.",
        "suspended": "This account has been suspended. Please contact support.",
        "pending": "This account is pending activation.",
    }

    def clean(self):
        email = (self.cleaned_data.get("username") or "").strip().lower()
        password = self.cleaned_data.get("password")

        if email and password is not None:
            self.cleaned_data["username"] = email
            self.user_cache = authenticate(
                self.request, username=email, password=password
            )
            if self.user_cache is None:
                # Only disclose account status after verifying the supplied password matches.
                existing_user = User.objects.filter(email__iexact=email).first()
                if existing_user is not None and existing_user.check_password(password):
                    if existing_user.account_status == User.AccountStatus.SUSPENDED:
                        raise ValidationError(
                            self.error_messages["suspended"],
                            code="suspended",
                        )
                    if existing_user.account_status == User.AccountStatus.PENDING:
                        raise ValidationError(
                            self.error_messages["pending"],
                            code="pending",
                        )
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(self.user_cache)

        return self.cleaned_data


class StyledPasswordChangeForm(PasswordChangeForm):
    """PasswordChangeForm with Bootstrap 5 styling."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class AdminUserCreationForm(forms.ModelForm):
    """Admin form for creating HireSphere users with hashed passwords."""

    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm Password", widget=forms.PasswordInput)

    class Meta:
        model = User
        fields = ("email", "account_role", "account_status")

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError("Passwords do not match.")
        return password2

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user


class AdminUserChangeForm(forms.ModelForm):
    """Admin form for updating HireSphere users without exposing password hashes."""

    password = ReadOnlyPasswordHashField(
        help_text="Raw passwords are not stored; use password change tools to reset."
    )

    class Meta:
        model = User
        fields = ("email", "password", "account_role", "account_status")
