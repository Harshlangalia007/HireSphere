"""Django Admin registration for HireSphere User and Candidate models."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.forms import AdminUserChangeForm, AdminUserCreationForm
from apps.accounts.models import Candidate, Recruiter, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin configuration tailored for HireSphere's single-role User model."""

    form = AdminUserChangeForm
    add_form = AdminUserCreationForm

    list_display = ("email", "account_role", "account_status", "last_login", "created_at")
    list_filter = ("account_role", "account_status")
    search_fields = ("email",)
    ordering = ("-created_at",)
    filter_horizontal = ()
    readonly_fields = ("created_at", "last_login")

    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Role & Status", {"fields": ("account_role", "account_status")}),
        ("Activity", {"fields": ("last_login", "created_at")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "account_role",
                    "account_status",
                    "password1",
                    "password2",
                ),
            },
        ),
    )


@admin.register(Candidate)
class CandidateAdmin(admin.ModelAdmin):
    """Candidate profile admin view."""

    list_display = ("candidate_id", "full_name", "user", "phone", "location")
    search_fields = ("full_name", "user__email", "location")


@admin.register(Recruiter)
class RecruiterAdmin(admin.ModelAdmin):
    """Recruiter verification admin view."""

    list_display = (
        "recruiter_id",
        "user",
        "linkedin_status",
        "approval_status",
        "linkedin_connected_at",
    )
    list_filter = ("linkedin_status", "approval_status")
    search_fields = ("user__email", "linkedin_member_id")
