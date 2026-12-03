"""Authentication and registration forms for HireSphere."""

from django import forms
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    ReadOnlyPasswordHashField,
)
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from apps.accounts.models import Candidate, User
from apps.accounts.validators import validate_phone_number, validate_resume_file
from apps.companies.models import Company, RecruiterEmployment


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


class CandidateProfileForm(forms.ModelForm):
    """Form allowing a candidate to update profile fields and resume file or URL."""

    resume_file = forms.FileField(
        label="Upload Resume File",
        required=False,
        widget=forms.ClearableFileInput(
            attrs={"class": "form-control", "accept": ".pdf,.doc,.docx"}
        ),
        help_text="Allowed formats: PDF, DOC, DOCX (max 5 MB).",
    )
    resume_url = forms.URLField(
        label="Or External Resume Link (HTTP/HTTPS)",
        required=False,
        max_length=500,
        validators=[URLValidator(schemes=["http", "https"])],
        widget=forms.URLInput(
            attrs={
                "class": "form-control",
                "placeholder": "https://drive.google.com/...",
            }
        ),
    )
    remove_resume = forms.BooleanField(
        label="Remove current resume",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    class Meta:
        model = Candidate
        fields = ("full_name", "phone", "location", "profile_summary")
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "+91 9876543210"}
            ),
            "location": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. Ahmedabad, Gujarat"}
            ),
            "profile_summary": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 4,
                    "placeholder": "Summarize your technical skills, projects, and experience...",
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only prefill the external URL input when the stored value is an external link.
        if self.instance and self.instance.is_external_resume:
            self.initial["resume_url"] = self.instance.resume_url
        else:
            self.initial["resume_url"] = ""

    def clean_full_name(self):
        full_name = (self.cleaned_data.get("full_name") or "").strip()
        if not full_name:
            raise ValidationError("Full name is required.")
        return full_name

    def clean_phone(self):
        cleaned = validate_phone_number(self.cleaned_data.get("phone"))
        return cleaned or None

    def clean_location(self):
        cleaned = (self.cleaned_data.get("location") or "").strip()
        return cleaned or None

    def clean_profile_summary(self):
        cleaned = (self.cleaned_data.get("profile_summary") or "").strip()
        if len(cleaned) > 5000:
            raise ValidationError("Profile summary cannot exceed 5000 characters.")
        return cleaned or None

    def clean_resume_file(self):
        uploaded_file = self.cleaned_data.get("resume_file")
        if uploaded_file:
            validate_resume_file(uploaded_file)
        return uploaded_file

    def clean_resume_url(self):
        return (self.cleaned_data.get("resume_url") or "").strip()

    def clean(self):
        cleaned_data = super().clean()
        resume_file = cleaned_data.get("resume_file")
        resume_url = cleaned_data.get("resume_url")
        remove_resume = cleaned_data.get("remove_resume")

        if resume_file and resume_url:
            raise ValidationError(
                "Please either upload a resume file or provide an external resume URL, not both."
            )

        if remove_resume and (resume_file or resume_url):
            raise ValidationError(
                "Cannot remove the current resume while uploading a new file or adding a new URL."
            )

        return cleaned_data


class CompanyClaimFormMixin(forms.Form):
    """Shared company selection/creation and employment claim validation."""

    existing_company = forms.ModelChoiceField(
        label="Select Existing Company",
        queryset=Company.objects.none(),
        required=False,
        empty_label="— Or enter a new company below —",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    company_name = forms.CharField(
        label="New Company Name",
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Acme Technologies Pvt Ltd"}
        ),
    )
    industry = forms.CharField(
        label="Industry",
        max_length=100,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Software & Cloud"}
        ),
    )
    location = forms.CharField(
        label="Company Location",
        max_length=150,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Bengaluru, India"}
        ),
    )
    website = forms.URLField(
        label="Company Website (HTTP/HTTPS)",
        max_length=255,
        required=False,
        validators=[URLValidator(schemes=["http", "https"])],
        widget=forms.URLInput(
            attrs={"class": "form-control", "placeholder": "https://example.com"}
        ),
    )
    employer_name = forms.CharField(
        label="Claimed Employer Name",
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Leave blank to match the company name above",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["existing_company"].queryset = Company.objects.filter(
            company_status=Company.CompanyStatus.ACTIVE
        ).order_by("company_name")

    def clean_company_name(self):
        return (self.cleaned_data.get("company_name") or "").strip()

    def clean_industry(self):
        return (self.cleaned_data.get("industry") or "").strip() or None

    def clean_location(self):
        return (self.cleaned_data.get("location") or "").strip() or None

    def clean_website(self):
        return (self.cleaned_data.get("website") or "").strip() or None

    def clean_employer_name(self):
        return (self.cleaned_data.get("employer_name") or "").strip()

    def validate_company_selection(self, cleaned_data):
        existing = cleaned_data.get("existing_company")
        company_name = cleaned_data.get("company_name") or ""

        if not existing and not company_name:
            raise ValidationError(
                "Please select an existing company or enter a new company name."
            )

        if existing and company_name:
            raise ValidationError(
                "Please either select an existing company or enter a new company, not both."
            )

        if not existing and company_name:
            if Company.objects.filter(company_name__iexact=company_name).exists():
                self.add_error(
                    "company_name",
                    "This company is already registered. Please select it from 'Select Existing Company' above.",
                )

        if not cleaned_data.get("employer_name"):
            cleaned_data["employer_name"] = existing.company_name if existing else company_name

        return cleaned_data


class RecruiterRegistrationForm(CompanyClaimFormMixin):
    """Form for registering a single-role RECRUITER account with company & employment claim."""

    email = forms.EmailField(
        label="Work Email Address",
        max_length=255,
        widget=forms.EmailInput(
            attrs={"class": "form-control", "placeholder": "recruiter@company.com", "autofocus": True}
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

    field_order = [
        "email",
        "password1",
        "password2",
        "existing_company",
        "company_name",
        "industry",
        "location",
        "website",
        "employer_name",
    ]

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email address already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two password fields did not match.")
        elif password1:
            temp_user = User(
                email=cleaned_data.get("email", ""),
                account_role=User.AccountRole.RECRUITER,
            )
            try:
                password_validation.validate_password(password1, user=temp_user)
            except ValidationError as exc:
                self.add_error("password1", exc)

        return self.validate_company_selection(cleaned_data)


class RecruiterEmploymentForm(CompanyClaimFormMixin):
    """Form allowing a logged-in recruiter to submit an employment claim."""

    def __init__(self, *args, recruiter=None, **kwargs):
        self.recruiter = recruiter
        super().__init__(*args, **kwargs)

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data = self.validate_company_selection(cleaned_data)
        existing = cleaned_data.get("existing_company")

        if self.recruiter and existing:
            if RecruiterEmployment.objects.filter(
                recruiter=self.recruiter, company=existing
            ).exists():
                raise ValidationError(
                    "You have already submitted an employment claim for this company."
                )

        return cleaned_data
