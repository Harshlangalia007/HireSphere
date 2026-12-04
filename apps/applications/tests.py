"""Automated tests for Feature 12: Job Applications (Internal & External Redirect)."""

from datetime import timedelta
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Candidate, Recruiter, User
from apps.applications.models import Application
from apps.companies.models import Company, RecruiterEmployment
from apps.jobs.models import ExternalJob, InternalJob, Job, JobSource


class JobApplicationsTests(TestCase):
    """Verify internal application flow, external redirects, recruiter review, and RBAC."""

    def setUp(self):
        self.company = Company.objects.create(
            company_name="NovaSoft",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.other_company = Company.objects.create(
            company_name="OtherCorp",
            company_status=Company.CompanyStatus.ACTIVE,
        )

        # Verified recruiter #1 and co-recruiter #2 at NovaSoft
        self.rec_user = User.objects.create_user(
            email="rec1@novasoft.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = Recruiter.objects.create(
            user=self.rec_user,
            linkedin_member_id="li-nova-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.company,
            employer_name="NovaSoft",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        self.colleague_user = User.objects.create_user(
            email="rec2@novasoft.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.colleague_recruiter = Recruiter.objects.create(
            user=self.colleague_user,
            linkedin_member_id="li-nova-2",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.colleague_recruiter,
            company=self.company,
            employer_name="NovaSoft",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        # Cross-company verified recruiter
        self.other_rec_user = User.objects.create_user(
            email="rec@othercorp.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.other_recruiter = Recruiter.objects.create(
            user=self.other_rec_user,
            linkedin_member_id="li-other-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.other_recruiter,
            company=self.other_company,
            employer_name="OtherCorp",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        # Candidate WITH resume and candidate WITHOUT resume
        self.cand_user = User.objects.create_user(
            email="cand1@example.com",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.candidate = Candidate.objects.create(
            user=self.cand_user,
            full_name="Aarav Mehta",
            location="Ahmedabad",
            resume_url="https://example.com/resumes/aarav.pdf",
        )

        self.no_resume_user = User.objects.create_user(
            email="cand_nores@example.com",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        Candidate.objects.create(user=self.no_resume_user, full_name="No Resume")

        # Internal jobs
        self.open_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Python Backend Developer",
            description="Build APIs at NovaSoft.",
            location="Ahmedabad",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        self.open_internal = InternalJob.objects.create(
            job=self.open_job,
            company=self.company,
            posted_by=self.recruiter,
            closing_date=timezone.localdate() + timedelta(days=7),
        )

        self.closed_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Closed Internal Role",
            description="No longer hiring.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.CLOSED,
        )
        InternalJob.objects.create(
            job=self.closed_job, company=self.company, posted_by=self.recruiter
        )

        # External jobs
        self.source = JobSource.objects.create(
            source_name="Greenhouse: ExtCo",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/extco/jobs?content=true",
            is_enabled=True,
        )
        self.ext_active = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title="External SRE",
            description="SRE role.",
            job_type=Job.JobType.REMOTE,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.ACTIVE,
        )
        ExternalJob.objects.create(
            job=self.ext_active,
            source=self.source,
            external_reference="ext-1",
            original_url="https://boards.greenhouse.io/extco/jobs/1",
            source_company_name="ExtCo",
        )
        self.ext_expired = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title="Expired External SRE",
            description="Old SRE role.",
            job_type=Job.JobType.REMOTE,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.EXPIRED,
        )
        ExternalJob.objects.create(
            job=self.ext_expired,
            source=self.source,
            external_reference="ext-old",
            original_url="https://boards.greenhouse.io/extco/jobs/old",
            source_company_name="ExtCo",
        )

    def test_candidate_apply_duplicate_guard_and_resume_requirement(self):
        apply_url = reverse("applications:apply_internal", args=[self.open_job.job_id])

        # Candidate without resume redirected to profile
        self.client.force_login(self.no_resume_user)
        no_res_resp = self.client.get(apply_url)
        self.assertEqual(no_res_resp.status_code, 302)
        self.assertIn(reverse("accounts:candidate_profile"), no_res_resp.url)

        # Candidate with resume applies cleanly
        self.client.force_login(self.cand_user)
        get_resp = self.client.get(apply_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "Submit Application")

        post_resp = self.client.post(
            apply_url,
            {"cover_letter": "Excited to contribute to NovaSoft backend systems."},
            follow=True,
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertContains(post_resp, "Python Backend Developer")
        self.assertEqual(
            Application.objects.filter(candidate=self.candidate, job=self.open_internal).count(),
            1,
        )
        app = Application.objects.get(candidate=self.candidate, job=self.open_internal)
        self.assertEqual(app.attempt_number, 1)
        self.assertEqual(app.application_status, Application.ApplicationStatus.APPLIED)

        # Duplicate active application blocked cleanly
        dup_resp = self.client.post(apply_url, {"cover_letter": "Second try"})
        self.assertEqual(dup_resp.status_code, 302)
        self.assertEqual(
            Application.objects.filter(candidate=self.candidate, job=self.open_internal).count(),
            1,
        )

        # Job detail now displays Applied status badge
        detail_resp = self.client.get(reverse("jobs:job_detail", args=[self.open_job.job_id]))
        self.assertContains(detail_resp, "Applied #1 (Applied)")

        # Closed internal job and external job rejected from internal apply endpoint
        self.client.post(reverse("applications:apply_internal", args=[self.closed_job.job_id]))
        self.assertEqual(Application.objects.filter(job_id=self.closed_job.job_id).count(), 0)
        self.client.post(reverse("applications:apply_internal", args=[self.ext_active.job_id]))
        self.assertEqual(Application.objects.count(), 1)

    def test_external_apply_redirect_active_vs_expired(self):
        active_redir = self.client.get(
            reverse("applications:external_apply_redirect", args=[self.ext_active.job_id])
        )
        self.assertEqual(active_redir.status_code, 302)
        self.assertEqual(active_redir.url, "https://boards.greenhouse.io/extco/jobs/1")

        expired_redir = self.client.get(
            reverse("applications:external_apply_redirect", args=[self.ext_expired.job_id])
        )
        self.assertEqual(expired_redir.status_code, 404)

    def test_recruiter_applicant_review_status_updates_resume_access_and_cross_company_denial(self):
        app = Application.objects.create(
            candidate=self.candidate,
            job=self.open_internal,
            attempt_number=1,
            application_status=Application.ApplicationStatus.APPLIED,
        )

        applicants_url = reverse(
            "applications:recruiter_job_applicants", args=[self.open_job.job_id]
        )
        status_url = reverse(
            "applications:recruiter_update_status", args=[app.application_id]
        )
        resume_url = reverse(
            "applications:recruiter_applicant_resume", args=[app.application_id]
        )

        # Candidate and cross-company recruiter get 403
        for unauthorized_user in (self.cand_user, self.other_rec_user):
            self.client.force_login(unauthorized_user)
            self.assertEqual(self.client.get(applicants_url).status_code, 403)
            self.assertEqual(
                self.client.post(
                    status_url,
                    {"application_status": Application.ApplicationStatus.SHORTLISTED},
                ).status_code,
                403,
            )
            self.assertEqual(self.client.get(resume_url).status_code, 403)

        # Co-recruiter verified at the SAME company can review applicants, access external resume, and update status
        self.client.force_login(self.colleague_user)
        list_resp = self.client.get(applicants_url)
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, "Aarav Mehta")

        ext_resume_resp = self.client.get(resume_url)
        self.assertEqual(ext_resume_resp.status_code, 302)
        self.assertEqual(ext_resume_resp.url, "https://example.com/resumes/aarav.pdf")

        # Recruiter cannot set WITHDRAWN
        self.client.post(
            status_url,
            {"application_status": Application.ApplicationStatus.WITHDRAWN},
        )
        app.refresh_from_db()
        self.assertEqual(app.application_status, Application.ApplicationStatus.APPLIED)

        # Valid transition APPLIED -> SHORTLISTED succeeds
        self.client.post(
            status_url,
            {"application_status": Application.ApplicationStatus.SHORTLISTED},
        )
        app.refresh_from_db()
        self.assertEqual(app.application_status, Application.ApplicationStatus.SHORTLISTED)


class RecruiterApplicantResumeDownloadTests(TransactionTestCase):
    """Test streaming FileResponse resume downloads for recruiters under autocommit."""

    def test_verified_company_recruiter_can_download_applicant_pdf_resume(self):
        company = Company.objects.create(
            company_name="ResumeTestCo",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        rec_user = User.objects.create_user(
            email="dl_rec@resumetest.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        recruiter = Recruiter.objects.create(
            user=rec_user,
            linkedin_member_id="li-resumetest-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=recruiter,
            company=company,
            employer_name="ResumeTestCo",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )
        cand_user = User.objects.create_user(
            email="dl_cand@resumetest.example",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        candidate = Candidate.objects.create(user=cand_user, full_name="Meera Shah")
        job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="QA Automation Lead",
            description="Automated QA role.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.ACTIVE,
        )
        internal_job = InternalJob.objects.create(
            job=job, company=company, posted_by=recruiter
        )
        app = Application.objects.create(
            candidate=candidate,
            job=internal_job,
            attempt_number=1,
            application_status=Application.ApplicationStatus.APPLIED,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            with override_settings(MEDIA_ROOT=tmpdir):
                self.client.force_login(cand_user)
                pdf_file = SimpleUploadedFile(
                    "cv.pdf",
                    b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF",
                    content_type="application/pdf",
                )
                up_resp = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {"full_name": "Meera Shah", "resume_file": pdf_file},
                )
                self.assertEqual(up_resp.status_code, 302)

                self.client.force_login(rec_user)
                dl_resp = self.client.get(
                    reverse("applications:recruiter_applicant_resume", args=[app.application_id])
                )
                self.assertEqual(dl_resp.status_code, 200)
                content = b"".join(dl_resp.streaming_content)
                dl_resp.close()
                self.assertTrue(content.startswith(b"%PDF-1.4"))


class ApplicationWithdrawalAndReapplicationTests(TestCase):
    """Verify Feature 13 withdrawal preservation, multi-attempt reapplication, and attempt caps."""

    def setUp(self):
        self.company = Company.objects.create(
            company_name="Reapply Labs",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.rec_user = User.objects.create_user(
            email="rec@reapply.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = Recruiter.objects.create(
            user=self.rec_user,
            linkedin_member_id="li-reapply-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.company,
            employer_name="Reapply Labs",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )
        self.cand_user = User.objects.create_user(
            email="cand1@reapply.example",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.candidate = Candidate.objects.create(
            user=self.cand_user,
            full_name="Priya Nair",
            resume_url="https://example.com/priya.pdf",
        )
        self.other_cand_user = User.objects.create_user(
            email="cand2@reapply.example",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        Candidate.objects.create(
            user=self.other_cand_user,
            full_name="Other Candidate",
            resume_url="https://example.com/other.pdf",
        )
        self.job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Full Stack Django Engineer",
            description="Build web apps.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        self.internal_job = InternalJob.objects.create(
            job=self.job, company=self.company, posted_by=self.recruiter
        )

    def test_withdraw_preserves_attempt_one_and_reapply_creates_attempt_two(self):
        apply_url = reverse("applications:apply_internal", args=[self.job.job_id])
        detail_url = reverse("jobs:job_detail", args=[self.job.job_id])

        self.client.force_login(self.cand_user)
        self.client.post(apply_url, {"cover_letter": "Attempt 1 cover letter"})
        attempt1 = Application.objects.get(candidate=self.candidate, job=self.internal_job)
        self.assertEqual(attempt1.attempt_number, 1)

        # Other candidate cannot withdraw attempt1 (403)
        self.client.force_login(self.other_cand_user)
        self.assertEqual(
            self.client.post(
                reverse("applications:withdraw_application", args=[attempt1.application_id])
            ).status_code,
            403,
        )

        # Owner withdraws attempt1 -> row preserved as WITHDRAWN
        self.client.force_login(self.cand_user)
        w_resp = self.client.post(
            reverse("applications:withdraw_application", args=[attempt1.application_id]),
            {"next": detail_url},
            follow=True,
        )
        self.assertEqual(w_resp.status_code, 200)
        attempt1.refresh_from_db()
        self.assertEqual(attempt1.application_status, Application.ApplicationStatus.WITHDRAWN)
        self.assertContains(w_resp, "Reapply (Attempt #2)")

        # Reapply creates Attempt #2 without overwriting Attempt #1
        self.client.post(apply_url, {"cover_letter": "Attempt 2 improved cover letter"})
        attempts = list(
            Application.objects.filter(
                candidate=self.candidate, job=self.internal_job
            ).order_by("attempt_number")
        )
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0].attempt_number, 1)
        self.assertEqual(attempts[0].application_status, Application.ApplicationStatus.WITHDRAWN)
        self.assertEqual(attempts[1].attempt_number, 2)
        self.assertEqual(attempts[1].application_status, Application.ApplicationStatus.APPLIED)

        # Active duplicate attempt while #2 is active is blocked
        self.client.post(apply_url, {"cover_letter": "Blocked duplicate"})
        self.assertEqual(
            Application.objects.filter(candidate=self.candidate, job=self.internal_job).count(),
            2,
        )

    def test_terminal_statuses_block_withdrawal_and_respect_max_attempt_limit(self):
        self.client.force_login(self.cand_user)
        apply_url = reverse("applications:apply_internal", args=[self.job.job_id])

        # Withdraw twice and submit attempt 3 (max_attempts = 3)
        for attempt_num in (1, 2):
            self.client.post(apply_url, {"cover_letter": f"Try {attempt_num}"})
            app = Application.objects.get(
                candidate=self.candidate, job=self.internal_job, attempt_number=attempt_num
            )
            self.client.post(
                reverse("applications:withdraw_application", args=[app.application_id])
            )

        self.client.post(apply_url, {"cover_letter": "Try 3"})
        attempt3 = Application.objects.get(
            candidate=self.candidate, job=self.internal_job, attempt_number=3
        )
        # Recruiter rejects attempt 3 -> candidate cannot withdraw or apply for attempt 4
        attempt3.application_status = Application.ApplicationStatus.REJECTED
        attempt3.save(update_fields=["application_status"])

        self.client.post(
            reverse("applications:withdraw_application", args=[attempt3.application_id])
        )
        attempt3.refresh_from_db()
        self.assertEqual(attempt3.application_status, Application.ApplicationStatus.REJECTED)

        # Even if attempt 3 were WITHDRAWN, max attempt limit (3) blocks attempt 4
        attempt3.application_status = Application.ApplicationStatus.WITHDRAWN
        attempt3.save(update_fields=["application_status"])
        self.client.post(apply_url, {"cover_letter": "Try 4"})
        self.assertEqual(
            Application.objects.filter(candidate=self.candidate, job=self.internal_job).count(),
            3,
        )
