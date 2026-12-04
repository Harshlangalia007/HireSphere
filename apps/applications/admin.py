"""Django Admin registration for `Application`."""

from django.contrib import admin

from apps.applications.models import Application


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "application_id",
        "candidate",
        "job",
        "attempt_number",
        "application_status",
        "applied_at",
    )
    list_filter = ("application_status",)
    search_fields = ("candidate__full_name", "candidate__user__email", "job__job__title")
