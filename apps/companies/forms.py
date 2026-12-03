"""Forms for creating and updating HireSphere companies."""

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from apps.companies.models import Company


class CompanyForm(forms.ModelForm):
    """Form for editing company profile details (used by verified recruiters)."""

    website = forms.URLField(
        label="Website (HTTP/HTTPS)",
        max_length=255,
        required=False,
        validators=[URLValidator(schemes=["http", "https"])],
        widget=forms.URLInput(
            attrs={"class": "form-control", "placeholder": "https://company.example.com"}
        ),
    )

    class Meta:
        model = Company
        fields = ("company_name", "industry", "location", "website")
        widgets = {
            "company_name": forms.TextInput(attrs={"class": "form-control"}),
            "industry": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. Software & Cloud"}
            ),
            "location": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "e.g. Ahmedabad, India"}
            ),
        }

    def clean_company_name(self):
        name = (self.cleaned_data.get("company_name") or "").strip()
        if not name:
            raise ValidationError("Company name is required.")

        qs = Company.objects.filter(company_name__iexact=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise ValidationError("A company with this name already exists.")
        return name

    def clean_industry(self):
        return (self.cleaned_data.get("industry") or "").strip() or None

    def clean_location(self):
        return (self.cleaned_data.get("location") or "").strip() or None

    def clean_website(self):
        return (self.cleaned_data.get("website") or "").strip() or None


class CompanyAdminForm(CompanyForm):
    """Extended company form allowing ADMIN users to set company_status."""

    class Meta(CompanyForm.Meta):
        fields = ("company_name", "industry", "location", "website", "company_status")
        widgets = {
            **CompanyForm.Meta.widgets,
            "company_status": forms.Select(attrs={"class": "form-select"}),
        }
