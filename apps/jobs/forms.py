"""Forms and validation for internal job creation, editing, and status changes."""

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.jobs.models import Job, RoleCategory


class InternalJobForm(forms.Form):
    """Form for creating or updating an internal job (company is locked server-side)."""

    title = forms.CharField(
        label="Job Title",
        max_length=255,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Backend Python Developer"}
        ),
    )
    job_type = forms.ChoiceField(
        label="Job Type",
        choices=Job.JobType.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    experience_level = forms.ChoiceField(
        label="Experience Level",
        choices=Job.ExperienceLevel.choices,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    location = forms.CharField(
        label="Location",
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "e.g. Ahmedabad, Gujarat or Remote"}
        ),
    )
    salary_min = forms.DecimalField(
        label="Minimum Salary",
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=0,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "placeholder": "e.g. 500000", "step": "0.01"}
        ),
    )
    salary_max = forms.DecimalField(
        label="Maximum Salary",
        max_digits=12,
        decimal_places=2,
        required=False,
        min_value=0,
        widget=forms.NumberInput(
            attrs={"class": "form-control", "placeholder": "e.g. 900000", "step": "0.01"}
        ),
    )
    closing_date = forms.DateField(
        label="Application Closing Date",
        required=False,
        widget=forms.DateInput(attrs={"class": "form-control", "type": "date"}),
    )
    description = forms.CharField(
        label="Job Description",
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 6,
                "placeholder": "Describe responsibilities, required skills, and qualifications...",
            }
        ),
    )

    def __init__(self, *args, original_closing_date=None, is_create=True, **kwargs):
        self.original_closing_date = original_closing_date
        self.is_create = is_create
        super().__init__(*args, **kwargs)

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Job title is required.")
        return title

    def clean_location(self):
        return (self.cleaned_data.get("location") or "").strip() or None

    def clean_description(self):
        desc = (self.cleaned_data.get("description") or "").strip()
        if not desc:
            raise ValidationError("Job description is required.")
        return desc

    def clean_closing_date(self):
        closing_date = self.cleaned_data.get("closing_date")
        if closing_date is not None:
            if (self.is_create or closing_date != self.original_closing_date) and (
                closing_date < timezone.localdate()
            ):
                raise ValidationError("Closing date cannot be in the past.")
        return closing_date

    def clean(self):
        cleaned_data = super().clean()
        salary_min = cleaned_data.get("salary_min")
        salary_max = cleaned_data.get("salary_max")

        if salary_min is not None and salary_max is not None and salary_min > salary_max:
            self.add_error(
                "salary_max",
                "Maximum salary must be greater than or equal to minimum salary.",
            )

        return cleaned_data


class JobStatusUpdateForm(forms.Form):
    """Form validating allowed manual job status transitions."""

    ALLOWED_TRANSITIONS = (
        (Job.Status.ACTIVE, "Active"),
        (Job.Status.CLOSED, "Closed"),
        (Job.Status.INACTIVE, "Inactive"),
    )

    new_status = forms.ChoiceField(choices=ALLOWED_TRANSITIONS)
    change_reason = forms.CharField(max_length=255, required=False)

    def clean_change_reason(self):
        return (self.cleaned_data.get("change_reason") or "").strip() or None


class JobFilterForm(forms.Form):
    """GET filter form for unified internal + external job search."""

    SORT_CHOICES = (
        ("newest", "Newest First"),
        ("relevance", "Highest Category Score"),
    )

    q = forms.CharField(
        label="Keyword",
        required=False,
        max_length=150,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Title, skill, or company...",
            }
        ),
    )
    category = forms.ModelChoiceField(
        label="Role Category",
        queryset=RoleCategory.objects.order_by("category_name"),
        required=False,
        empty_label="All Categories",
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    location = forms.CharField(
        label="Location",
        required=False,
        max_length=150,
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "City or Remote"}
        ),
    )
    job_type = forms.ChoiceField(
        label="Job Type",
        choices=[("", "All Job Types"), *Job.JobType.choices],
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    experience_level = forms.ChoiceField(
        label="Experience Level",
        choices=[("", "All Levels"), *Job.ExperienceLevel.choices],
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    origin_type = forms.ChoiceField(
        label="Source Type",
        choices=[
            ("", "All Sources (Internal & External)"),
            (Job.OriginType.INTERNAL, "Internal (HireSphere)"),
            (Job.OriginType.EXTERNAL, "External (Aggregated)"),
        ],
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )
    include_expired = forms.BooleanField(
        label="Include expired external listings",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )
    sort = forms.ChoiceField(
        label="Sort By",
        choices=SORT_CHOICES,
        required=False,
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def clean_q(self):
        return (self.cleaned_data.get("q") or "").strip()

    def clean_location(self):
        return (self.cleaned_data.get("location") or "").strip()
