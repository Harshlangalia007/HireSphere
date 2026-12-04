"""Automated tests for Feature 07: Internal Job Management & Status History."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Recruiter
from apps.companies.models import Company, RecruiterEmployment
from apps.jobs.models import InternalJob, Job, JobStatusHistory

User = get_user_model()


class InternalJobManagementTests(TestCase):
    """Verify verified-recruiter gate, company lock, ownership, and status history."""

    def setUp(self):
        self.company = Company.objects.create(
            company_name="Nimbus Systems",
            industry="Cloud",
            location="Pune",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.other_company = Company.objects.create(
            company_name="Vertex Labs",
            industry="FinTech",
            location="Mumbai",
            company_status=Company.CompanyStatus.ACTIVE,
        )

        # Verified recruiter #1 at Nimbus Systems
        self.rec_user = User.objects.create_user(
            email="verified_hr@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = Recruiter.objects.create(
            user=self.rec_user,
            linkedin_member_id="li-nimbus-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        self.verified_emp = RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        # Co-recruiter #2 at the SAME company (Nimbus Systems)
        self.colleague_user = User.objects.create_user(
            email="colleague@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.colleague = Recruiter.objects.create(
            user=self.colleague_user,
            linkedin_member_id="li-nimbus-2",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.colleague,
            company=self.company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        # Unapproved (PENDING) recruiter
        self.pending_rec_user = User.objects.create_user(
            email="pending@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.pending_recruiter = Recruiter.objects.create(
            user=self.pending_rec_user,
            approval_status=Recruiter.ApprovalStatus.PENDING,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.pending_recruiter,
            company=self.company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )

        self.candidate_user = User.objects.create_user(
            email="cand_job@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.admin_user = User.objects.create_superuser(
            email="admin_job@example.com",
            password="HireSphere!2026",
        )

    def test_unverified_recruiter_and_non_recruiters_blocked_from_posting(self):
        create_url = reverse("jobs:internal_job_create")
        manage_url = reverse("jobs:recruiter_job_list")

        self.assertEqual(self.client.get(create_url).status_code, 302)
        self.assertEqual(self.client.get(manage_url).status_code, 302)

        for blocked in (self.candidate_user, self.admin_user, self.pending_rec_user):
            self.client.force_login(blocked)
            self.assertEqual(self.client.get(create_url).status_code, 403)
            self.assertEqual(self.client.post(create_url, {"title": "Hack"}).status_code, 403)
            self.assertEqual(self.client.get(manage_url).status_code, 403)

    def test_create_internal_job_locks_company_sets_expires_at_and_records_history(self):
        self.client.force_login(self.rec_user)
        closing = timezone.localdate() + timedelta(days=14)

        resp = self.client.post(
            reverse("jobs:internal_job_create"),
            {
                "title": "Backend Python Developer",
                "job_type": Job.JobType.FULL_TIME,
                "experience_level": Job.ExperienceLevel.JUNIOR,
                "location": "Pune, India",
                "salary_min": "600000.00",
                "salary_max": "900000.00",
                "closing_date": closing.isoformat(),
                "description": "Build Django and MariaDB backend services.",
                # Tampering attempt to switch company must be ignored
                "company": self.other_company.company_id,
            },
        )
        job = Job.objects.get(title="Backend Python Developer")
        self.assertRedirects(resp, reverse("jobs:job_detail", kwargs={"job_id": job.job_id}))

        self.assertEqual(job.origin_type, Job.OriginType.INTERNAL)
        self.assertEqual(job.status, Job.Status.ACTIVE)
        self.assertIsNotNone(job.posted_at)
        self.assertIsNotNone(job.expires_at)
        local_expires = timezone.localtime(job.expires_at)
        self.assertEqual(local_expires.date(), closing)
        self.assertEqual((local_expires.hour, local_expires.minute, local_expires.second), (23, 59, 59))

        internal = InternalJob.objects.get(job=job)
        self.assertEqual(internal.company, self.company)
        self.assertEqual(internal.posted_by, self.recruiter)
        self.assertEqual(internal.salary_min, Decimal("600000.00"))
        self.assertEqual(internal.salary_max, Decimal("900000.00"))

        history = list(JobStatusHistory.objects.filter(job=job))
        self.assertEqual(len(history), 1)
        self.assertIsNone(history[0].old_status)
        self.assertEqual(history[0].new_status, Job.Status.ACTIVE)

        # Public company detail shows the active open position
        company_resp = self.client.get(
            reverse("companies:company_detail", kwargs={"company_id": self.company.company_id})
        )
        self.assertContains(company_resp, "Backend Python Developer")

    def test_job_validation_rejects_bad_salary_and_past_closing_date(self):
        self.client.force_login(self.rec_user)
        yesterday = timezone.localdate() - timedelta(days=1)

        bad_resp = self.client.post(
            reverse("jobs:internal_job_create"),
            {
                "title": "Invalid Job",
                "job_type": Job.JobType.FULL_TIME,
                "experience_level": Job.ExperienceLevel.ENTRY_LEVEL,
                "salary_min": "1000000",
                "salary_max": "500000",
                "closing_date": yesterday.isoformat(),
                "description": "Test",
            },
        )
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, "Maximum salary must be greater than or equal to minimum salary.")
        self.assertContains(bad_resp, "Closing date cannot be in the past.")
        self.assertEqual(Job.objects.count(), 0)

    def test_strict_poster_ownership_and_status_history_transitions(self):
        job = Job.objects.create(
            title="Database Engineer",
            description="Optimize MariaDB queries.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            origin_type=Job.OriginType.INTERNAL,
            status=Job.Status.ACTIVE,
            posted_at=timezone.now(),
        )
        internal = InternalJob.objects.create(
            job=job,
            company=self.company,
            posted_by=self.recruiter,
        )
        JobStatusHistory.objects.create(
            job=job,
            old_status=None,
            new_status=Job.Status.ACTIVE,
            change_reason="Initial internal job posting",
        )

        edit_url = reverse("jobs:internal_job_edit", kwargs={"job_id": job.job_id})
        status_url = reverse("jobs:internal_job_status", kwargs={"job_id": job.job_id})
        detail_url = reverse("jobs:job_detail", kwargs={"job_id": job.job_id})

        # Same-company co-recruiter, candidate, and pending recruiter cannot edit or change status
        for blocked in (self.colleague_user, self.candidate_user, self.pending_rec_user):
            self.client.force_login(blocked)
            self.assertEqual(self.client.get(edit_url).status_code, 403)
            self.assertEqual(
                self.client.post(status_url, {"new_status": "CLOSED"}).status_code, 403
            )

        # Public/candidate sees ACTIVE job without status history
        self.client.force_login(self.candidate_user)
        cand_detail = self.client.get(detail_url)
        self.assertEqual(cand_detail.status_code, 200)
        self.assertNotContains(cand_detail, "Status History")

        # Owner edits job (company stays locked) and closes it
        self.client.force_login(self.rec_user)
        edit_resp = self.client.post(
            edit_url,
            {
                "title": "Senior Database Engineer",
                "job_type": Job.JobType.REMOTE,
                "experience_level": Job.ExperienceLevel.SENIOR,
                "location": "Remote",
                "description": "Manage InnoDB clusters.",
                "company": self.other_company.company_id,
            },
        )
        self.assertRedirects(edit_resp, detail_url)
        job.refresh_from_db()
        internal.refresh_from_db()
        self.assertEqual(job.title, "Senior Database Engineer")
        self.assertEqual(internal.company, self.company)

        # No-op status transition does NOT add a history row
        self.client.post(status_url, {"new_status": Job.Status.ACTIVE})
        self.assertEqual(JobStatusHistory.objects.filter(job=job).count(), 1)

        # Close job -> appends history row
        self.client.post(
            status_url,
            {"new_status": Job.Status.CLOSED, "change_reason": "Position filled"},
        )
        job.refresh_from_db()
        self.assertEqual(job.status, Job.Status.CLOSED)
        self.assertEqual(JobStatusHistory.objects.filter(job=job).count(), 2)

        # Closed job returns 404 to candidate/co-recruiter, 200 to owner and admin
        for non_owner in (self.candidate_user, self.colleague_user):
            self.client.force_login(non_owner)
            self.assertEqual(self.client.get(detail_url).status_code, 404)

        self.client.force_login(self.rec_user)
        owner_detail = self.client.get(detail_url)
        self.assertEqual(owner_detail.status_code, 200)
        self.assertContains(owner_detail, "Position filled")

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(detail_url).status_code, 200)

        # If recruiter switches to another verified company, they lose edit rights on old company's job
        self.verified_emp.delete()
        RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.other_company,
            employer_name="Vertex Labs",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )
        self.client.force_login(self.rec_user)
        self.assertEqual(self.client.get(edit_url).status_code, 403)
