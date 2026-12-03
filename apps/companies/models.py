"""Models mapped to existing hiresphere `companies` and `recruiter_employments` tables."""

from django.db import models

from apps.accounts.models import Recruiter


class Company(models.Model):
    """Registered company record mapped to the existing MariaDB `companies` table."""

    class CompanyStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"

    company_id = models.BigAutoField(primary_key=True)
    company_name = models.CharField(max_length=200)
    industry = models.CharField(max_length=100, blank=True, null=True)
    location = models.CharField(max_length=150, blank=True, null=True)
    website = models.CharField(max_length=255, blank=True, null=True)
    company_status = models.CharField(
        max_length=20,
        choices=CompanyStatus.choices,
        default=CompanyStatus.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "companies"
        verbose_name = "Company"
        verbose_name_plural = "Companies"

    def __str__(self):
        return self.company_name


class RecruiterEmployment(models.Model):
    """Recruiter-to-company employment claim mapped to `recruiter_employments`."""

    class VerificationMethod(models.TextChoices):
        LINKEDIN = "LINKEDIN", "LinkedIn"
        MANUAL = "MANUAL", "Manual"

    class VerificationStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        VERIFIED = "VERIFIED", "Verified"
        REJECTED = "REJECTED", "Rejected"

    employment_id = models.BigAutoField(primary_key=True)
    recruiter = models.ForeignKey(
        Recruiter,
        on_delete=models.CASCADE,
        db_column="recruiter_id",
        related_name="employments",
    )
    company = models.ForeignKey(
        Company,
        on_delete=models.CASCADE,
        db_column="company_id",
        related_name="recruiter_employments",
    )
    employer_name = models.CharField(max_length=200, blank=True, null=True)
    verification_method = models.CharField(
        max_length=20,
        choices=VerificationMethod.choices,
        default=VerificationMethod.MANUAL,
    )
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
    )
    verified_at = models.DateTimeField(blank=True, null=True)
    checked_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        managed = False
        db_table = "recruiter_employments"
        verbose_name = "Recruiter Employment"
        verbose_name_plural = "Recruiter Employments"
        constraints = [
            models.UniqueConstraint(
                fields=["recruiter", "company"],
                name="uq_recruiter_company",
            )
        ]

    def __str__(self):
        return f"{self.recruiter} @ {self.company} ({self.verification_status})"
