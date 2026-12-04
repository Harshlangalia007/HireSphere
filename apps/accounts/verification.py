"""Recruiter verification, email-domain matching, and job-posting gate helpers."""

from urllib.parse import urlparse

from apps.accounts.models import Recruiter
from apps.companies.models import Company, RecruiterEmployment


def check_email_domain_match(user_email, company_website):
    """
    Compare a recruiter's email domain against the company's website domain.

    Returns 'MATCH', 'MISMATCH', or 'N/A' (when website or email is missing).
    """
    email = (user_email or "").strip().lower()
    website = (company_website or "").strip()
    if "@" not in email or not website:
        return "N/A"

    email_domain = email.rsplit("@", 1)[1].strip()
    parsed = urlparse(website if "://" in website else f"https://{website}")
    site_host = (parsed.hostname or "").lower()
    if site_host.startswith("www."):
        site_host = site_host[4:]

    if not email_domain or not site_host:
        return "N/A"
    return "MATCH" if email_domain == site_host else "MISMATCH"


def recalculate_recruiter_approval_status(recruiter):
    """
    Recompute `recruiter.approval_status` from all associated employment records:
    - Any VERIFIED claim -> APPROVED
    - Else any PENDING claim -> PENDING
    - Else any REJECTED claim -> REJECTED
    - Else -> PENDING
    """
    statuses = set(recruiter.employments.values_list("verification_status", flat=True))
    if RecruiterEmployment.VerificationStatus.VERIFIED in statuses:
        new_status = Recruiter.ApprovalStatus.APPROVED
    elif RecruiterEmployment.VerificationStatus.PENDING in statuses:
        new_status = Recruiter.ApprovalStatus.PENDING
    elif RecruiterEmployment.VerificationStatus.REJECTED in statuses:
        new_status = Recruiter.ApprovalStatus.REJECTED
    else:
        new_status = Recruiter.ApprovalStatus.PENDING

    if recruiter.approval_status != new_status:
        recruiter.approval_status = new_status
        recruiter.save(update_fields=["approval_status"])
    return new_status


def get_verified_companies(recruiter):
    """Return active Company queryset where `recruiter` holds a VERIFIED employment."""
    return (
        Company.objects.filter(
            company_status=Company.CompanyStatus.ACTIVE,
            recruiter_employments__recruiter=recruiter,
            recruiter_employments__verification_status=(
                RecruiterEmployment.VerificationStatus.VERIFIED
            ),
        )
        .distinct()
        .order_by("company_name")
    )


def get_verified_company(recruiter):
    """Return the recruiter's single verified active Company, or None."""
    return get_verified_companies(recruiter).first()


def can_post_internal_jobs(user):
    """
    Return True only when `user` is an active, APPROVED RECRUITER with at least
    one VERIFIED employment on an ACTIVE company.
    """
    if not user or not user.is_authenticated or not user.is_active or not user.is_recruiter:
        return False

    recruiter = Recruiter.objects.filter(user=user).first()
    if recruiter is None or recruiter.approval_status != Recruiter.ApprovalStatus.APPROVED:
        return False

    return get_verified_companies(recruiter).exists()
