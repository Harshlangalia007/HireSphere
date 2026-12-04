"""Automated tests for Feature 07 & Feature 08 in `apps.jobs`."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Recruiter
from apps.companies.models import Company, RecruiterEmployment
from apps.jobs.models import (
    CategoryKeyword,
    ExternalJob,
    FetchLog,
    InternalJob,
    Job,
    JobCategory,
    JobKeyword,
    JobSource,
    JobStatusHistory,
    Keyword,
    RoleCategory,
)
from apps.jobs.services.aggregation import sync_job_source
from apps.jobs.services.classification import classify_job, seed_starter_rules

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


def _mock_response(payload, status_code=200):
    response = Mock()
    response.status_code = status_code
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


class ExternalJobAggregationTests(TestCase):
    """Verify public ATS adapters, deduplication, 2-fetch expiry, and fetch logs."""

    def setUp(self):
        self.gh_source = JobSource.objects.create(
            source_name="Greenhouse: Acme Cloud",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
            is_enabled=True,
        )
        self.lever_source = JobSource.objects.create(
            source_name="Lever: Beta Labs",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://api.lever.co/v0/postings/betalabs?mode=json",
            is_enabled=True,
        )
        self.ashby_source = JobSource.objects.create(
            source_name="Ashby: Gamma AI",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://api.ashbyhq.com/posting-api/job-board/gamma",
            is_enabled=False,
        )

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_greenhouse_lever_ashby_adapters_and_partial_success(self, mock_get):
        mock_get.return_value = _mock_response(
            {
                "jobs": [
                    {
                        "id": 1001,
                        "title": "Senior Backend Engineer",
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/1001",
                        "location": {"name": "Remote - India"},
                        "content": "&lt;p&gt;Build &lt;strong&gt;Django&lt;/strong&gt; APIs.&lt;/p&gt;",
                        "updated_at": "2026-04-01T10:00:00Z",
                    },
                    {
                        "id": 1002,
                        "title": "Unsafe Job",
                        "absolute_url": "javascript:alert(1)",
                        "location": {"name": "Remote"},
                        "content": "<p>Invalid URL should fail safely.</p>",
                    },
                ]
            }
        )
        gh_summary = sync_job_source(self.gh_source)
        self.assertEqual(gh_summary.fetch_status, FetchLog.FetchStatus.PARTIAL_SUCCESS)
        self.assertEqual(gh_summary.jobs_fetched, 2)
        self.assertEqual(gh_summary.jobs_added, 1)
        self.assertEqual(len(gh_summary.errors), 1)

        ext_gh = ExternalJob.objects.select_related("job").get(
            source=self.gh_source, external_reference="1001"
        )
        self.assertEqual(ext_gh.job.origin_type, Job.OriginType.EXTERNAL)
        self.assertEqual(ext_gh.job.job_type, Job.JobType.REMOTE)
        self.assertEqual(ext_gh.job.experience_level, Job.ExperienceLevel.SENIOR)
        self.assertEqual(ext_gh.source_company_name, "Acme Cloud")
        self.assertNotIn("<p>", ext_gh.job.description)
        self.assertIn("Build Django APIs.", ext_gh.job.description)

        # Lever same job title does NOT merge across sources
        mock_get.return_value = _mock_response(
            [
                {
                    "id": "lev-1",
                    "text": "Senior Backend Engineer",
                    "hostedUrl": "https://jobs.lever.co/betalabs/lev-1",
                    "createdAt": 1775037600000,
                    "workplaceType": "remote",
                    "categories": {"commitment": "Full-time", "location": "Bengaluru"},
                    "descriptionPlain": "Distributed systems in Python and MariaDB.",
                }
            ]
        )
        lever_summary = sync_job_source(self.lever_source)
        self.assertEqual(lever_summary.fetch_status, FetchLog.FetchStatus.SUCCESS)
        self.assertEqual(lever_summary.jobs_added, 1)
        self.assertEqual(Job.objects.filter(title="Senior Backend Engineer").count(), 2)

        # Ashby adapter normalizes cleanly
        mock_get.return_value = _mock_response(
            {
                "jobs": [
                    {
                        "id": "ash-9",
                        "title": "Junior QA Engineer",
                        "location": "Ahmedabad",
                        "isRemote": False,
                        "employmentType": "FullTime",
                        "descriptionPlain": "Automated Playwright and pytest test suites.",
                        "publishedAt": "2026-04-02T09:30:00Z",
                        "jobUrl": "https://jobs.ashbyhq.com/gamma/ash-9",
                    }
                ]
            }
        )
        ashby_summary = sync_job_source(self.ashby_source)
        self.assertEqual(ashby_summary.fetch_status, FetchLog.FetchStatus.SUCCESS)
        ext_ash = ExternalJob.objects.select_related("job").get(
            source=self.ashby_source, external_reference="ash-9"
        )
        self.assertEqual(ext_ash.job.experience_level, Job.ExperienceLevel.JUNIOR)
        self.assertEqual(ext_ash.source_company_name, "Gamma AI")

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_deduplication_two_fetch_expiry_and_restoration(self, mock_get):
        t0 = timezone.now() - timedelta(hours=5)

        job_a = {
            "id": 201,
            "title": "Platform Engineer",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/201",
            "location": {"name": "Pune"},
            "content": "<p>Kubernetes and Terraform.</p>",
        }
        job_b = {
            "id": 202,
            "title": "Data Analyst Intern",
            "absolute_url": "https://boards.greenhouse.io/acme/jobs/202",
            "location": {"name": "Remote"},
            "content": "<p>SQL and dashboards.</p>",
        }

        # Fetch 1: A and B appear
        mock_get.return_value = _mock_response({"jobs": [job_a, job_b]})
        res1 = sync_job_source(self.gh_source, now=t0)
        self.assertEqual(res1.jobs_added, 2)
        ext_b = ExternalJob.objects.select_related("job").get(
            source=self.gh_source, external_reference="202"
        )
        self.assertEqual(ext_b.job.status, Job.Status.ACTIVE)

        # Fetch 2: B missing once -> still ACTIVE
        mock_get.return_value = _mock_response({"jobs": [job_a]})
        res2 = sync_job_source(self.gh_source, now=t0 + timedelta(hours=1))
        self.assertEqual(res2.jobs_updated, 1)
        self.assertEqual(res2.jobs_expired, 0)
        ext_b.refresh_from_db()
        self.assertEqual(ext_b.job.status, Job.Status.ACTIVE)

        # Fetch 3: B missing twice consecutively -> marked EXPIRED and preserved
        mock_get.return_value = _mock_response({"jobs": [job_a]})
        res3 = sync_job_source(self.gh_source, now=t0 + timedelta(hours=2))
        self.assertEqual(res3.jobs_expired, 1)
        ext_b.job.refresh_from_db()
        self.assertEqual(ext_b.job.status, Job.Status.EXPIRED)
        self.assertTrue(
            JobStatusHistory.objects.filter(
                job=ext_b.job,
                old_status=Job.Status.ACTIVE,
                new_status=Job.Status.EXPIRED,
            ).exists()
        )

        # Expired external job remains publicly viewable (200 OK) with expired warning
        detail_resp = self.client.get(reverse("jobs:job_detail", args=[ext_b.job_id]))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, "Listing Expired")
        self.assertContains(detail_resp, "External Listing Expired")

        # Fetch 4: API timeout logs FAILED and leaves job A ACTIVE
        mock_get.side_effect = requests.Timeout("Connection timed out")
        res4 = sync_job_source(self.gh_source, now=t0 + timedelta(hours=3))
        self.assertEqual(res4.fetch_status, FetchLog.FetchStatus.FAILED)
        self.assertIn("Timeout", res4.fetch_log.error_summary)
        ext_a = ExternalJob.objects.select_related("job").get(
            source=self.gh_source, external_reference="201"
        )
        self.assertEqual(ext_a.job.status, Job.Status.ACTIVE)

        # Fetch 5: B reappears -> restored EXPIRED -> ACTIVE
        mock_get.side_effect = None
        mock_get.return_value = _mock_response({"jobs": [job_a, job_b]})
        res5 = sync_job_source(self.gh_source, now=t0 + timedelta(hours=4))
        self.assertEqual(res5.jobs_restored, 1)
        ext_b.job.refresh_from_db()
        self.assertEqual(ext_b.job.status, Job.Status.ACTIVE)
        active_detail = self.client.get(reverse("jobs:job_detail", args=[ext_b.job_id]))
        self.assertContains(active_detail, "Apply on External Site")

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_fetch_external_jobs_command_and_dry_run(self, mock_get):
        mock_get.return_value = _mock_response({"jobs": []})
        out = StringIO()
        call_command("fetch_external_jobs", "--dry-run", stdout=out)
        self.assertEqual(FetchLog.objects.count(), 0)
        self.assertIn("[DRY RUN]", out.getvalue())

        mock_get.return_value = _mock_response({"jobs": []})
        out = StringIO()
        call_command("fetch_external_jobs", stdout=out)
        # Only 2 enabled sources ran; disabled Ashby source skipped
        self.assertEqual(FetchLog.objects.count(), 2)
        self.assertEqual(FetchLog.objects.filter(source=self.ashby_source).count(), 0)


class RuleBasedClassificationTests(TestCase):
    """Verify Feature 09 (`5T + 2K + C`) scoring, anti-generic guards, hooks, and commands."""

    def test_seed_idempotency_exact_formula_and_boundary_safeguards(self):
        cats1, kws1, rules1 = seed_starter_rules()
        self.assertEqual(cats1, 9)
        self.assertGreater(kws1, 50)
        self.assertGreater(rules1, 50)

        # Second run is completely idempotent
        cats2, kws2, rules2 = seed_starter_rules()
        self.assertEqual(cats2, 0)
        self.assertEqual(kws2, 0)
        self.assertEqual(rules2, rules1)

        # Python alone in description must NOT trigger AI / Machine Learning,
        # while Backend matches title + description cleanly with exact 5T + 2K + C.
        job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Backend Django Developer",
            description="Build REST APIs using Python and MariaDB.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        results = classify_job(job)
        category_scores = {jc.category.category_name: jc.match_score for jc in results}

        self.assertIn("Backend Engineering", category_scores)
        self.assertNotIn("AI / Machine Learning", category_scores)
        # Backend: T=2 (backend, django), K=2 (python, mariadb), C=3.00+4.00+1.50+2.50 = 11.00
        # Score = 5*2 + 2*2 + 11.00 = 25.00
        self.assertEqual(category_scores["Backend Engineering"], Decimal("25.00"))

        # Boundary safeguard: "JavaScript Developer" must NOT match "java"
        js_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Senior JavaScript React Developer",
            description="Build responsive SPA frontends in TypeScript and React.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.ACTIVE,
        )
        classify_job(js_job)
        matched_words = set(
            JobKeyword.objects.filter(job=js_job).values_list("keyword__keyword_text", flat=True)
        )
        self.assertIn("javascript", matched_words)
        self.assertNotIn("java", matched_words)

    def test_title_beats_description_and_reclassification_replaces_stale_categories(self):
        cat = RoleCategory.objects.create(category_name="Test Domain", description="Custom test")
        kw_title = Keyword.objects.create(keyword_text="customstack")
        CategoryKeyword.objects.create(category=cat, keyword=kw_title, weight=Decimal("1.50"))

        title_match_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="CustomStack Engineer",
            description="General systems work.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        desc_match_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Software Engineer",
            description="Experience with CustomStack required.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        res_title = classify_job(title_match_job)
        res_desc = classify_job(desc_match_job)
        # Title: 5*1 + 2*0 + 1.50 = 6.50 >= 6.00 (passes)
        self.assertEqual(len(res_title), 1)
        self.assertEqual(res_title[0].match_score, Decimal("6.50"))
        # Description only: 5*0 + 2*1 + 1.50 = 3.50 < 6.00 (rejected)
        self.assertEqual(len(res_desc), 0)

        # Reclassify after changing job content completely
        seed_starter_rules()
        title_match_job.title = "Playwright QA Automation Engineer"
        title_match_job.description = "Own Selenium and pytest regression suites."
        title_match_job.save(update_fields=["title", "description"])
        classify_job(title_match_job)
        assigned_names = list(
            JobCategory.objects.filter(job=title_match_job).values_list(
                "category__category_name", flat=True
            )
        )
        self.assertEqual(assigned_names, ["QA & Testing"])
        self.assertFalse(
            JobCategory.objects.filter(job=title_match_job, category=cat).exists()
        )

    def test_internal_job_create_and_edit_hooks_render_badges(self):
        seed_starter_rules()
        company = Company.objects.create(
            company_name="Orbit Tech",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        rec_user = User.objects.create_user(
            email="cls_recruiter@orbit.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        recruiter = Recruiter.objects.create(
            user=rec_user,
            linkedin_member_id="li-orbit-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=recruiter,
            company=company,
            employer_name="Orbit Tech",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )
        self.client.force_login(rec_user)

        create_resp = self.client.post(
            reverse("jobs:internal_job_create"),
            {
                "title": "DevOps Kubernetes Engineer",
                "job_type": Job.JobType.FULL_TIME,
                "experience_level": Job.ExperienceLevel.SENIOR,
                "location": "Remote",
                "description": "Manage Terraform, Docker, and CI/CD pipelines on AWS.",
            },
            follow=True,
        )
        self.assertEqual(create_resp.status_code, 200)
        created_job = Job.objects.get(title="DevOps Kubernetes Engineer")
        self.assertTrue(
            JobCategory.objects.filter(
                job=created_job, category__category_name="DevOps & Cloud"
            ).exists()
        )
        self.assertContains(create_resp, "DevOps &amp; Cloud")

        # Edit job into Mobile Development -> category updates automatically
        self.client.post(
            reverse("jobs:internal_job_edit", args=[created_job.job_id]),
            {
                "title": "Flutter Mobile Developer",
                "job_type": Job.JobType.FULL_TIME,
                "experience_level": Job.ExperienceLevel.MID_LEVEL,
                "location": "Pune",
                "description": "Build Android and iOS apps with Dart and Kotlin.",
            },
        )
        updated_cats = list(
            JobCategory.objects.filter(job=created_job).values_list(
                "category__category_name", flat=True
            )
        )
        self.assertEqual(updated_cats, ["Mobile Development"])

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_external_sync_hook_and_management_commands(self, mock_get):
        out = StringIO()
        call_command("seed_classification_rules", stdout=out)
        self.assertIn("Seeded classification rules:", out.getvalue())

        source = JobSource.objects.create(
            source_name="Greenhouse: Neural Corp",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/neural/jobs?content=true",
            is_enabled=True,
        )
        mock_get.return_value = _mock_response(
            {
                "jobs": [
                    {
                        "id": 9001,
                        "title": "Machine Learning Engineer",
                        "absolute_url": "https://boards.greenhouse.io/neural/jobs/9001",
                        "location": {"name": "Bengaluru"},
                        "content": "<p>Train PyTorch and TensorFlow deep learning models for NLP.</p>",
                    }
                ]
            }
        )
        sync_job_source(source)
        ext_job = ExternalJob.objects.select_related("job").get(
            source=source, external_reference="9001"
        )
        self.assertTrue(
            JobCategory.objects.filter(
                job=ext_job.job, category__category_name="AI / Machine Learning"
            ).exists()
        )

        # Delete classification rows and reclassify via `classify_jobs` command
        JobCategory.objects.filter(job=ext_job.job).delete()
        cmd_out = StringIO()
        call_command("classify_jobs", f"--job-id={ext_job.job_id}", stdout=cmd_out)
        self.assertIn("Classified 1 job(s).", cmd_out.getvalue())
        self.assertTrue(
            JobCategory.objects.filter(
                job=ext_job.job, category__category_name="AI / Machine Learning"
            ).exists()
        )

        # Reclassify all command
        JobCategory.objects.filter(job=ext_job.job).delete()
        all_out = StringIO()
        call_command("classify_jobs", "--all", stdout=all_out)
        self.assertTrue(JobCategory.objects.filter(job=ext_job.job).exists())
