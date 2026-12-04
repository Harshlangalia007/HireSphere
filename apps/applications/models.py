"""Application models mapped to existing `applications` table."""

from django.db import models
from django.utils import timezone

from apps.accounts.models import Candidate
from apps.jobs.models import InternalJob


class Application(models.Model):
    """Internal job application record mapped to MariaDB `applications`."""

    class ApplicationStatus(models.TextChoices):
        APPLIED = "APPLIED", "Applied"
        UNDER_REVIEW = "UNDER_REVIEW", "Under Review"
        SHORTLISTED = "SHORTLISTED", "Shortlisted"
        REJECTED = "REJECTED", "Rejected"
        ACCEPTED = "ACCEPTED", "Accepted"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    application_id = models.BigAutoField(primary_key=True)
    candidate = models.ForeignKey(
        Candidate,
        on_delete=models.CASCADE,
        db_column="candidate_id",
        related_name="applications",
    )
    job = models.ForeignKey(
        InternalJob,
        on_delete=models.CASCADE,
        db_column="job_id",
        related_name="applications",
    )
    attempt_number = models.PositiveIntegerField(default=1)
    application_status = models.CharField(
        max_length=20,
        choices=ApplicationStatus.choices,
        default=ApplicationStatus.APPLIED,
    )
    applied_at = models.DateTimeField(default=timezone.now)
    cover_letter = models.TextField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = "applications"
        verbose_name = "Application"
        verbose_name_plural = "Applications"
        ordering = ("-applied_at", "-application_id")
        constraints = [
            models.UniqueConstraint(
                fields=("candidate", "job", "attempt_number"),
                name="uq_candidate_job_attempt",
            ),
        ]

    WITHDRAWABLE_STATUSES = (
        ApplicationStatus.APPLIED,
        ApplicationStatus.UNDER_REVIEW,
        ApplicationStatus.SHORTLISTED,
    )

    @property
    def is_active_attempt(self):
        return self.application_status != self.ApplicationStatus.WITHDRAWN

    @property
    def can_withdraw(self):
        return self.application_status in self.WITHDRAWABLE_STATUSES

    def __str__(self):
        return (
            f"Application #{self.application_id}: {self.candidate.full_name} -> "
            f"{self.job.job.title} ({self.application_status})"
        )
