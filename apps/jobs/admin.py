"""Django Admin registration for Job, InternalJob, and JobStatusHistory."""

from django.contrib import admin

from apps.jobs.models import InternalJob, Job, JobStatusHistory


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = (
        "job_id",
        "title",
        "origin_type",
        "job_type",
        "experience_level",
        "status",
        "posted_at",
    )
    list_filter = ("origin_type", "status", "job_type", "experience_level")
    search_fields = ("title", "location")


@admin.register(InternalJob)
class InternalJobAdmin(admin.ModelAdmin):
    list_display = ("job", "company", "posted_by", "closing_date", "salary_min", "salary_max")
    search_fields = ("job__title", "company__company_name", "posted_by__user__email")


@admin.register(JobStatusHistory)
class JobStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("history_id", "job", "old_status", "new_status", "changed_at", "change_reason")
    list_filter = ("new_status",)
    search_fields = ("job__title", "change_reason")
