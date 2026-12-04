"""Models mapped to existing hiresphere `jobs`, `internal_jobs`, and `job_status_history`."""

from django.db import models

from apps.accounts.models import Recruiter
from apps.companies.models import Company


class Job(models.Model):
    """Base job record mapped to the existing MariaDB `jobs` table."""

    class JobType(models.TextChoices):
        FULL_TIME = "FULL_TIME", "Full Time"
        PART_TIME = "PART_TIME", "Part Time"
        CONTRACT = "CONTRACT", "Contract"
        INTERNSHIP = "INTERNSHIP", "Internship"
        REMOTE = "REMOTE", "Remote"

    class ExperienceLevel(models.TextChoices):
        ENTRY_LEVEL = "ENTRY_LEVEL", "Entry Level"
        JUNIOR = "JUNIOR", "Junior"
        MID_LEVEL = "MID_LEVEL", "Mid Level"
        SENIOR = "SENIOR", "Senior"
        EXPERIENCED = "EXPERIENCED", "Experienced"

    class OriginType(models.TextChoices):
        INTERNAL = "INTERNAL", "Internal"
        EXTERNAL = "EXTERNAL", "External"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        CLOSED = "CLOSED", "Closed"
        EXPIRED = "EXPIRED", "Expired"
        INACTIVE = "INACTIVE", "Inactive"

    job_id = models.BigAutoField(primary_key=True)
    title = models.CharField(max_length=255)
    description = models.TextField()
    location = models.CharField(max_length=200, blank=True, null=True)
    job_type = models.CharField(max_length=20, choices=JobType.choices)
    experience_level = models.CharField(max_length=20, choices=ExperienceLevel.choices)
    origin_type = models.CharField(max_length=20, choices=OriginType.choices)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    posted_at = models.DateTimeField(blank=True, null=True)
    expires_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        managed = False
        db_table = "jobs"
        verbose_name = "Job"
        verbose_name_plural = "Jobs"

    def __str__(self):
        return f"{self.title} ({self.origin_type} - {self.status})"


class InternalJob(models.Model):
    """1:1 subtype for recruiter-posted internal jobs mapped to `internal_jobs`."""

    job = models.OneToOneField(
        Job,
        on_delete=models.CASCADE,
        primary_key=True,
        db_column="job_id",
        related_name="internal_detail",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        db_column="company_id",
        related_name="internal_jobs",
    )
    posted_by = models.ForeignKey(
        Recruiter,
        on_delete=models.CASCADE,
        db_column="posted_by",
        related_name="posted_internal_jobs",
    )
    closing_date = models.DateField(blank=True, null=True)
    salary_min = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )
    salary_max = models.DecimalField(
        max_digits=12, decimal_places=2, blank=True, null=True
    )

    class Meta:
        managed = False
        db_table = "internal_jobs"
        verbose_name = "Internal Job"
        verbose_name_plural = "Internal Jobs"

    def __str__(self):
        return f"{self.job.title} @ {self.company.company_name}"


class JobStatusHistory(models.Model):
    """Append-only audit trail mapped to `job_status_history`."""

    history_id = models.BigAutoField(primary_key=True)
    job = models.ForeignKey(
        Job,
        on_delete=models.CASCADE,
        db_column="job_id",
        related_name="status_history",
    )
    old_status = models.CharField(
        max_length=20,
        choices=Job.Status.choices,
        blank=True,
        null=True,
    )
    new_status = models.CharField(max_length=20, choices=Job.Status.choices)
    changed_at = models.DateTimeField(auto_now_add=True)
    change_reason = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        managed = False
        db_table = "job_status_history"
        verbose_name = "Job Status History"
        verbose_name_plural = "Job Status History"
        ordering = ("-changed_at", "-history_id")

    def __str__(self):
        return f"Job #{self.job_id}: {self.old_status} -> {self.new_status}"


class JobSource(models.Model):
    """Registered external job feed source mapped to `job_sources`."""

    class SourceType(models.TextChoices):
        PUBLIC_API = "PUBLIC_API", "Public API"
        PARTNER_API = "PARTNER_API", "Partner API"

    source_id = models.BigAutoField(primary_key=True)
    source_name = models.CharField(max_length=150, unique=True)
    source_type = models.CharField(max_length=20, choices=SourceType.choices)
    base_url = models.CharField(max_length=500, blank=True, null=True)
    is_enabled = models.BooleanField(default=True)
    last_fetch_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "job_sources"
        verbose_name = "Job Source"
        verbose_name_plural = "Job Sources"
        ordering = ("source_name",)

    def __str__(self):
        return f"{self.source_name} ({self.source_type})"


class ExternalJob(models.Model):
    """External-specific job metadata mapped 1:1 to `external_jobs`."""

    job = models.OneToOneField(
        Job,
        on_delete=models.CASCADE,
        primary_key=True,
        db_column="job_id",
        related_name="external_detail",
    )
    source = models.ForeignKey(
        JobSource,
        on_delete=models.RESTRICT,
        db_column="source_id",
        related_name="external_jobs",
    )
    external_reference = models.CharField(max_length=255)
    original_url = models.CharField(max_length=1000)
    source_company_name = models.CharField(max_length=200, blank=True, null=True)
    source_posted_at = models.DateTimeField(blank=True, null=True)
    fetched_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(blank=True, null=True)
    raw_payload = models.JSONField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = "external_jobs"
        verbose_name = "External Job"
        verbose_name_plural = "External Jobs"
        constraints = [
            models.UniqueConstraint(
                fields=("source", "external_reference"),
                name="uq_source_external_reference",
            ),
        ]

    def __str__(self):
        return f"{self.job.title} [{self.source.source_name}:{self.external_reference}]"


class FetchLog(models.Model):
    """Audit log entry for external aggregation sync runs mapped to `fetch_logs`."""

    class FetchStatus(models.TextChoices):
        RUNNING = "RUNNING", "Running"
        SUCCESS = "SUCCESS", "Success"
        PARTIAL_SUCCESS = "PARTIAL_SUCCESS", "Partial Success"
        FAILED = "FAILED", "Failed"

    fetch_log_id = models.BigAutoField(primary_key=True)
    source = models.ForeignKey(
        JobSource,
        on_delete=models.CASCADE,
        db_column="source_id",
        related_name="fetch_logs",
    )
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    jobs_fetched = models.PositiveIntegerField(default=0)
    jobs_added = models.PositiveIntegerField(default=0)
    jobs_updated = models.PositiveIntegerField(default=0)
    fetch_status = models.CharField(
        max_length=20,
        choices=FetchStatus.choices,
        default=FetchStatus.RUNNING,
    )
    error_summary = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = "fetch_logs"
        verbose_name = "Fetch Log"
        verbose_name_plural = "Fetch Logs"
        ordering = ("-started_at", "-fetch_log_id")

    def __str__(self):
        return f"{self.source.source_name} [{self.fetch_status}] @ {self.started_at:%Y-%m-%d %H:%M}"
