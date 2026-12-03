"""Django Admin registration for Company and RecruiterEmployment."""

from django.contrib import admin

from apps.companies.models import Company, RecruiterEmployment


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    list_display = ("company_id", "company_name", "industry", "location", "company_status", "created_at")
    list_filter = ("company_status",)
    search_fields = ("company_name", "industry", "location")


@admin.register(RecruiterEmployment)
class RecruiterEmploymentAdmin(admin.ModelAdmin):
    list_display = (
        "employment_id",
        "recruiter",
        "company",
        "employer_name",
        "verification_method",
        "verification_status",
        "verified_at",
    )
    list_filter = ("verification_method", "verification_status")
    search_fields = ("recruiter__user__email", "company__company_name", "employer_name")
