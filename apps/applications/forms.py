"""Forms and validation for internal job applications and recruiter status review."""

from django import forms

from apps.applications.models import Application


class ApplicationCreateForm(forms.Form):
    """Form capturing an optional cover letter when applying to an internal job."""

    cover_letter = forms.CharField(
        label="Cover Letter (Optional)",
        required=False,
        max_length=5000,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 5,
                "placeholder": "Briefly share why you are a strong fit for this role...",
            }
        ),
    )

    def clean_cover_letter(self):
        return (self.cleaned_data.get("cover_letter") or "").strip() or None


class ApplicationStatusUpdateForm(forms.Form):
    """Recruiter-managed status transitions (explicitly excludes WITHDRAWN)."""

    RECRUITER_ALLOWED_STATUSES = (
        (Application.ApplicationStatus.APPLIED, "Applied"),
        (Application.ApplicationStatus.UNDER_REVIEW, "Under Review"),
        (Application.ApplicationStatus.SHORTLISTED, "Shortlisted"),
        (Application.ApplicationStatus.REJECTED, "Rejected"),
        (Application.ApplicationStatus.ACCEPTED, "Accepted"),
    )

    application_status = forms.ChoiceField(
        choices=RECRUITER_ALLOWED_STATUSES,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
