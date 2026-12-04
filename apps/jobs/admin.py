"""Django Admin registration for Job, InternalJob, and JobStatusHistory."""

from django.contrib import admin

from apps.jobs.models import (
    ExternalJob,
    FetchLog,
    InternalJob,
    Job,
    JobSource,
    JobStatusHistory,
    Keyword,
    RoleCategory,
)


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


@admin.register(JobSource)
class JobSourceAdmin(admin.ModelAdmin):
    list_display = ("source_id", "source_name", "source_type", "is_enabled", "last_fetch_at")
    list_filter = ("source_type", "is_enabled")
    search_fields = ("source_name", "base_url")


@admin.register(ExternalJob)
class ExternalJobAdmin(admin.ModelAdmin):
    list_display = (
        "job",
        "source",
        "external_reference",
        "source_company_name",
        "last_seen_at",
        "fetched_at",
    )
    list_filter = ("source",)
    search_fields = ("job__title", "external_reference", "source_company_name")


@admin.register(FetchLog)
class FetchLogAdmin(admin.ModelAdmin):
    list_display = (
        "fetch_log_id",
        "source",
        "fetch_status",
        "jobs_fetched",
        "jobs_added",
        "jobs_updated",
        "started_at",
        "completed_at",
    )
    list_filter = ("fetch_status", "source")
    search_fields = ("source__source_name", "error_summary")


@admin.register(RoleCategory)
class RoleCategoryAdmin(admin.ModelAdmin):
    list_display = ("category_id", "category_name", "keyword_rule_count", "description")
    search_fields = ("category_name",)

    @admin.display(description="Keyword Rules")
    def keyword_rule_count(self, obj):
        return obj.category_keywords.count()


@admin.register(Keyword)
class KeywordAdmin(admin.ModelAdmin):
    list_display = ("keyword_id", "keyword_text")
    search_fields = ("keyword_text",)
