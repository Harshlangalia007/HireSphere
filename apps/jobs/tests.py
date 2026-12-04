"""Automated tests for Feature 07 & Feature 08 in `apps.jobs`."""

from datetime import timedelta
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Candidate, Recruiter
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
    SavedJob,
)
from apps.jobs.services.aggregation import sync_enabled_sources, sync_job_source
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


class MultiCompanyAggregationTests(TestCase):
    """Verify balanced 10-job targeting, seed command, expiry dates, and saved_jobs FK consistency."""

    def test_seed_job_sources_idempotent_and_preserves_enabled_flag(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            seed_path = Path(tmpdir) / "sources.json"
            seed_path.write_text(
                json.dumps(
                    [
                        {
                            "source_name": "Greenhouse: Discord",
                            "source_type": "PUBLIC_API",
                            "base_url": "https://boards-api.greenhouse.io/v1/boards/discord/jobs?content=true",
                            "is_enabled": True,
                        },
                        {
                            "source_name": "Lever: Spotify",
                            "source_type": "PUBLIC_API",
                            "base_url": "https://api.lever.co/v0/postings/spotify?mode=json",
                            "is_enabled": True,
                        },
                    ]
                ),
                encoding="utf-8",
            )
            out1 = StringIO()
            call_command("seed_job_sources", f"--file={seed_path}", stdout=out1)
            self.assertEqual(JobSource.objects.count(), 2)
            self.assertIn("created=2", out1.getvalue())

            # Admin disables Spotify; re-seeding without --reset-enabled preserves disabled flag
            spotify = JobSource.objects.get(source_name="Lever: Spotify")
            spotify.is_enabled = False
            spotify.save(update_fields=["is_enabled"])

            out2 = StringIO()
            call_command("seed_job_sources", f"--file={seed_path}", stdout=out2)
            spotify.refresh_from_db()
            self.assertFalse(spotify.is_enabled)
            self.assertIn("created=0", out2.getvalue())

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_balanced_ten_active_target_one_source_failure_and_historical_preservation(self, mock_get):
        s_gh = JobSource.objects.create(
            source_name="Greenhouse: Alpha",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/alpha/jobs?content=true",
            is_enabled=True,
        )
        s_lever = JobSource.objects.create(
            source_name="Lever: Beta",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://api.lever.co/v0/postings/beta?mode=json",
            is_enabled=True,
        )
        s_ashby = JobSource.objects.create(
            source_name="Ashby: Gamma",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://api.ashbyhq.com/posting-api/job-board/gamma",
            is_enabled=True,
        )
        s_down = JobSource.objects.create(
            source_name="Ashby: DownCo",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://api.ashbyhq.com/posting-api/job-board/downco",
            is_enabled=True,
        )

        gh_jobs = [
            {
                "id": f"gh-{i}",
                "title": f"Backend Engineer {i}",
                "absolute_url": f"https://boards.greenhouse.io/alpha/jobs/{i}",
                "location": {"name": "Remote - " + ("A" * 240)},
                "content": "<p>Python Django microservices.</p>",
            }
            for i in range(1, 9)
        ]
        lever_jobs = [
            {
                "id": f"lev-{i}",
                "text": f"Frontend Engineer {i}",
                "hostedUrl": f"https://jobs.lever.co/beta/lev-{i}",
                "createdAt": 1775037600000,
                "categories": {"commitment": "Full-time", "location": "Bengaluru"},
                "descriptionPlain": "React and TypeScript UI.",
            }
            for i in range(1, 9)
        ]
        ashby_jobs = [
            {
                "id": f"ash-{i}",
                "title": f"DevOps Engineer {i}",
                "location": "Pune",
                "isRemote": True,
                "employmentType": "FullTime",
                "descriptionPlain": "Kubernetes and Terraform.",
                "publishedAt": "2026-04-02T09:30:00Z",
                "jobUrl": f"https://jobs.ashbyhq.com/gamma/ash-{i}",
                "isListed": True,
            }
            for i in range(1, 9)
        ]
        # Add 1 unlisted Ashby item and 1 already-expired Ashby item
        ashby_jobs.append(
            {
                "id": "ash-unlisted",
                "title": "Hidden Role",
                "jobUrl": "https://jobs.ashbyhq.com/gamma/hidden",
                "isListed": False,
            }
        )
        ashby_jobs.append(
            {
                "id": "ash-past-due",
                "title": "Expired Role",
                "jobUrl": "https://jobs.ashbyhq.com/gamma/expired",
                "expiresAt": "2020-01-01T00:00:00Z",
                "isListed": True,
            }
        )

        def router(url, **kwargs):
            if "downco" in url:
                raise requests.Timeout("DownCo timed out")
            if "greenhouse" in url:
                return _mock_response({"jobs": gh_jobs})
            if "lever" in url:
                return _mock_response(lever_jobs)
            return _mock_response({"jobs": ashby_jobs})

        mock_get.side_effect = router
        t0 = timezone.now() - timedelta(hours=6)

        summaries = sync_enabled_sources(now=t0, target_active=10)
        summary_map = {s.source.source_name: s for s in summaries}
        self.assertEqual(summary_map["Ashby: DownCo"].fetch_status, FetchLog.FetchStatus.FAILED)

        # Target of 10 active jobs maintained evenly across the 3 healthy sources (3-4 each)
        active_external = Job.objects.filter(
            origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE
        )
        self.assertEqual(active_external.count(), 10)
        self.assertEqual(ExternalJob.objects.filter(source=s_ashby).count(), 4)
        self.assertEqual(ExternalJob.objects.filter(source=s_gh).count(), 3)
        self.assertEqual(ExternalJob.objects.filter(source=s_lever).count(), 3)
        self.assertFalse(ExternalJob.objects.filter(external_reference="ash-unlisted").exists())
        self.assertFalse(ExternalJob.objects.filter(external_reference="ash-past-due").exists())
        # Verify location sliced safely to <= 200 chars for MariaDB VARCHAR(200)
        sample_gh = ExternalJob.objects.select_related("job").filter(source=s_gh).first()
        self.assertLessEqual(len(sample_gh.job.location), 200)

        # Running again is idempotent: 10 active jobs, 0 duplicates added
        out = StringIO()
        call_command("fetch_external_jobs", stdout=out)
        self.assertEqual(
            Job.objects.filter(origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE).count(),
            10,
        )
        self.assertIn("active_external_jobs=10", out.getvalue())

        # Verify historical preservation & active replenishment when jobs go missing twice:
        # total DB external rows become 12 (>10) and active external jobs replenish back to 10!
        gh_jobs_reduced = [j for j in gh_jobs if j["id"] not in {"gh-1", "gh-2"}]
        tracked_ext = ExternalJob.objects.get(source=s_gh, external_reference="gh-1")
        def router_missing(url, **kwargs):
            if "downco" in url:
                raise requests.Timeout("DownCo timed out")
            if "greenhouse" in url:
                return _mock_response({"jobs": gh_jobs_reduced})
            if "lever" in url:
                return _mock_response(lever_jobs)
            return _mock_response({"jobs": ashby_jobs})

        mock_get.side_effect = router_missing
        after_cmd = timezone.now() + timedelta(hours=1)
        sync_enabled_sources(now=after_cmd, target_active=10)
        sync_enabled_sources(now=after_cmd + timedelta(hours=1), target_active=10)

        tracked_ext.job.refresh_from_db()
        self.assertEqual(tracked_ext.job.status, Job.Status.EXPIRED)

        # Total stored external jobs > 10 (expired preserved + replacements), active == 10
        self.assertEqual(
            Job.objects.filter(origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE).count(),
            10,
        )
        self.assertEqual(
            Job.objects.filter(origin_type=Job.OriginType.EXTERNAL, status=Job.Status.EXPIRED).count(),
            2,
        )
        self.assertEqual(ExternalJob.objects.count(), 12)

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_fewer_than_ten_available_never_fabricates(self, mock_get):
        JobSource.objects.create(
            source_name="Greenhouse: TinyCo",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/tinyco/jobs?content=true",
            is_enabled=True,
        )
        mock_get.return_value = _mock_response(
            {
                "jobs": [
                    {
                        "id": "only-1",
                        "title": "Solo Engineer",
                        "absolute_url": "https://boards.greenhouse.io/tinyco/jobs/1",
                        "content": "<p>Python role.</p>",
                    },
                    {
                        "id": "only-2",
                        "title": "Second Engineer",
                        "absolute_url": "https://boards.greenhouse.io/tinyco/jobs/2",
                        "content": "<p>Django role.</p>",
                    },
                ]
            }
        )
        sync_enabled_sources(target_active=10)
        self.assertEqual(
            Job.objects.filter(origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE).count(),
            2,
        )


class SavedExternalJobConsistencyTests(TransactionTestCase):
    """Verify expiring external jobs keeps existing `saved_jobs` FK references intact."""

    @patch("apps.jobs.aggregators.base.requests.get")
    def test_saved_external_job_preserved_when_marked_expired(self, mock_get):
        created_temp_table = False
        if "saved_jobs" not in connection.introspection.table_names():
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS saved_jobs (
                        candidate_id BIGINT NOT NULL,
                        job_id BIGINT NOT NULL,
                        saved_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (candidate_id, job_id),
                        CONSTRAINT fk_saved_candidate FOREIGN KEY (candidate_id) REFERENCES candidates (candidate_id),
                        CONSTRAINT fk_saved_job FOREIGN KEY (job_id) REFERENCES jobs (job_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """
                )
            created_temp_table = True

        try:
            source = JobSource.objects.create(
                source_name="Greenhouse: SaveTestCo",
                source_type=JobSource.SourceType.PUBLIC_API,
                base_url="https://boards-api.greenhouse.io/v1/boards/savetest/jobs?content=true",
                is_enabled=True,
            )
            t0 = timezone.now() - timedelta(hours=5)
            mock_get.return_value = _mock_response(
                {
                    "jobs": [
                        {
                            "id": "keep-1",
                            "title": "Keep Active Engineer",
                            "absolute_url": "https://boards.greenhouse.io/savetest/jobs/1",
                            "content": "<p>Python</p>",
                        },
                        {
                            "id": "save-1",
                            "title": "Saved Soon-To-Expire Engineer",
                            "absolute_url": "https://boards.greenhouse.io/savetest/jobs/2",
                            "content": "<p>Django</p>",
                        },
                    ]
                }
            )
            sync_job_source(source, now=t0)
            saved_ext = ExternalJob.objects.select_related("job").get(
                source=source, external_reference="save-1"
            )

            cand_user = User.objects.create_user(
                email="saver@example.com",
                password="StrongPass!123",
                account_role=User.AccountRole.CANDIDATE,
                account_status=User.AccountStatus.ACTIVE,
            )
            cand = Candidate.objects.create(user=cand_user)
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO saved_jobs (candidate_id, job_id) VALUES (%s, %s)",
                    [cand.candidate_id, saved_ext.job_id],
                )

            # Next 2 clean fetches omit save-1 -> marked EXPIRED instead of deleting row
            mock_get.return_value = _mock_response(
                {
                    "jobs": [
                        {
                            "id": "keep-1",
                            "title": "Keep Active Engineer",
                            "absolute_url": "https://boards.greenhouse.io/savetest/jobs/1",
                            "content": "<p>Python</p>",
                        }
                    ]
                }
            )
            sync_job_source(source, now=t0 + timedelta(hours=1))
            sync_job_source(source, now=t0 + timedelta(hours=2))

            saved_ext.job.refresh_from_db()
            self.assertEqual(saved_ext.job.status, Job.Status.EXPIRED)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM saved_jobs WHERE candidate_id = %s AND job_id = %s",
                    [cand.candidate_id, saved_ext.job_id],
                )
                self.assertEqual(cursor.fetchone()[0], 1)

            detail_resp = self.client.get(reverse("jobs:job_detail", args=[saved_ext.job_id]))
            self.assertEqual(detail_resp.status_code, 200)
            self.assertContains(detail_resp, "Listing Expired")
        finally:
            if created_temp_table:
                with connection.cursor() as cursor:
                    cursor.execute("DROP TABLE IF EXISTS saved_jobs;")


class UnifiedJobSearchTests(TestCase):
    """Verify Feature 10 unified public `/jobs/` search, multi-filters, expired toggle, and pagination."""

    def setUp(self):
        seed_starter_rules()
        self.company = Company.objects.create(
            company_name="Apex Cloud",
            industry="Cloud",
            location="Pune",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        rec_user = User.objects.create_user(
            email="search_recruiter@apex.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        recruiter = Recruiter.objects.create(
            user=rec_user,
            linkedin_member_id="li-apex-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        self.source = JobSource.objects.create(
            source_name="Greenhouse: Zenith",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/zenith/jobs?content=true",
            is_enabled=True,
        )

        # Active internal job (high Backend score)
        self.internal_active = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Senior Backend Django Engineer",
            description="Django, Python, FastAPI, PostgreSQL, REST API, microservices.",
            location="Pune",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.ACTIVE,
            posted_at=timezone.now() - timedelta(days=1),
        )
        InternalJob.objects.create(
            job=self.internal_active, company=self.company, posted_by=recruiter
        )
        classify_job(self.internal_active)

        # Closed internal job (must remain hidden from public search)
        self.internal_closed = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Closed Secret Internal Role",
            description="Private closed internal listing.",
            location="Pune",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.CLOSED,
            posted_at=timezone.now() - timedelta(days=2),
        )
        InternalJob.objects.create(
            job=self.internal_closed, company=self.company, posted_by=recruiter
        )

        # Active external job (lower Backend score)
        self.external_active = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title="Junior Python API Developer",
            description="Work with Python and MariaDB.",
            location="Remote - India",
            job_type=Job.JobType.REMOTE,
            experience_level=Job.ExperienceLevel.JUNIOR,
            status=Job.Status.ACTIVE,
            posted_at=timezone.now(),
        )
        ExternalJob.objects.create(
            job=self.external_active,
            source=self.source,
            external_reference="zen-1",
            original_url="https://boards.greenhouse.io/zenith/jobs/1",
            source_company_name="Zenith Labs",
        )
        classify_job(self.external_active)

        # Expired external job (hidden by default; shown when include_expired=on)
        self.external_expired = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title="Legacy Expired Backend Role",
            description="Django and MariaDB maintenance.",
            location="Remote",
            job_type=Job.JobType.REMOTE,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.EXPIRED,
            posted_at=timezone.now() - timedelta(days=5),
        )
        ExternalJob.objects.create(
            job=self.external_expired,
            source=self.source,
            external_reference="zen-old",
            original_url="https://boards.greenhouse.io/zenith/jobs/old",
            source_company_name="Zenith Labs",
        )
        classify_job(self.external_expired)

    def test_unified_search_defaults_expired_toggle_and_multi_filters(self):
        list_url = reverse("jobs:job_list")

        # Default search shows both active internal and active external, hides closed & expired
        resp = self.client.get(list_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Senior Backend Django Engineer")
        self.assertContains(resp, "Junior Python API Developer")
        self.assertNotContains(resp, "Closed Secret Internal Role")
        self.assertNotContains(resp, "Legacy Expired Backend Role")

        # Include expired surfaces expired external job with EXPIRED badge while keeping closed internal hidden
        exp_resp = self.client.get(list_url, {"include_expired": "on"})
        self.assertContains(exp_resp, "Legacy Expired Backend Role")
        self.assertContains(exp_resp, "EXPIRED")
        self.assertNotContains(exp_resp, "Closed Secret Internal Role")

        # Multi-filter combination across keyword (company name), origin, job_type, location
        filtered = self.client.get(
            list_url,
            {
                "q": "Zenith Labs",
                "origin_type": Job.OriginType.EXTERNAL,
                "job_type": Job.JobType.REMOTE,
                "location": "Remote",
            },
        )
        self.assertContains(filtered, "Junior Python API Developer")
        self.assertNotContains(filtered, "Senior Backend Django Engineer")

        # Category relevance sorting places higher-score internal job first despite older posted_at
        backend_cat = RoleCategory.objects.get(category_name="Backend Engineering")
        rel_resp = self.client.get(
            list_url,
            {"category": backend_cat.category_id, "sort": "relevance"},
        )
        jobs_page = list(rel_resp.context["jobs"])
        self.assertEqual(jobs_page[0].job_id, self.internal_active.job_id)

    def test_pagination_preserves_filter_querystring(self):
        for i in range(13):
            Job.objects.create(
                origin_type=Job.OriginType.EXTERNAL,
                title=f"Paginated Cloud Engineer {i}",
                description="Cloud infrastructure role.",
                location="Remote",
                job_type=Job.JobType.REMOTE,
                experience_level=Job.ExperienceLevel.MID_LEVEL,
                status=Job.Status.ACTIVE,
                posted_at=timezone.now() - timedelta(minutes=i + 1),
            )
        resp = self.client.get(
            reverse("jobs:job_list"),
            {"origin_type": Job.OriginType.EXTERNAL, "page": 2},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context["is_paginated"])
        self.assertIn("origin_type=EXTERNAL", resp.context["filter_querystring"])
        self.assertGreaterEqual(len(resp.context["jobs"]), 2)


class SavedJobsTests(TestCase):
    """Verify Feature 11 candidate bookmarks, composite PK, retention, and role access."""

    def setUp(self):
        self.company = Company.objects.create(
            company_name="Beacon Corp",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.rec_user = User.objects.create_user(
            email="save_rec@beacon.example",
            password="StrongPass!123",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = Recruiter.objects.create(
            user=self.rec_user,
            linkedin_member_id="li-beacon-1",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        self.admin_user = User.objects.create_user(
            email="save_admin@beacon.example",
            password="StrongPass!123",
            account_role=User.AccountRole.ADMIN,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.cand_user = User.objects.create_user(
            email="save_cand@beacon.example",
            password="StrongPass!123",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.candidate = Candidate.objects.create(user=self.cand_user, full_name="Save Tester")
        self.source = JobSource.objects.create(
            source_name="Greenhouse: BeaconExt",
            source_type=JobSource.SourceType.PUBLIC_API,
            base_url="https://boards-api.greenhouse.io/v1/boards/beaconext/jobs?content=true",
            is_enabled=True,
        )

        self.internal_job = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Saved Internal Backend Role",
            description="Internal role description.",
            location="Surat",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.ACTIVE,
        )
        InternalJob.objects.create(
            job=self.internal_job, company=self.company, posted_by=self.recruiter
        )

        self.external_job = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title="Saved External Cloud Role",
            description="External role description.",
            location="Remote",
            job_type=Job.JobType.REMOTE,
            experience_level=Job.ExperienceLevel.SENIOR,
            status=Job.Status.ACTIVE,
        )
        ExternalJob.objects.create(
            job=self.external_job,
            source=self.source,
            external_reference="b-101",
            original_url="https://boards.greenhouse.io/beaconext/jobs/101",
            source_company_name="BeaconExt",
        )

    def test_role_based_access_for_saved_jobs(self):
        saved_url = reverse("jobs:saved_job_list")
        toggle_url = reverse("jobs:toggle_save_job", args=[self.internal_job.job_id])

        # Anonymous redirected to login
        self.assertEqual(self.client.get(saved_url).status_code, 302)
        self.assertEqual(self.client.post(toggle_url).status_code, 302)

        # Recruiter and Admin receive 403 Forbidden
        for user in (self.rec_user, self.admin_user):
            self.client.force_login(user)
            self.assertEqual(self.client.get(saved_url).status_code, 403)
            self.assertEqual(self.client.post(toggle_url).status_code, 403)

    def test_candidate_save_unsave_duplicate_prevention_and_expired_retention(self):
        self.client.force_login(self.cand_user)

        # Save both internal and external active jobs
        for job in (self.internal_job, self.external_job):
            resp = self.client.post(
                reverse("jobs:toggle_save_job", args=[job.job_id]),
                {"next": reverse("jobs:job_detail", args=[job.job_id])},
                follow=True,
            )
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "Remove from Saved")

        self.assertEqual(SavedJob.objects.filter(candidate=self.candidate).count(), 2)

        # ORM duplicate insert prevented cleanly via get_or_create
        SavedJob.objects.get_or_create(candidate=self.candidate, job=self.internal_job)
        self.assertEqual(SavedJob.objects.filter(candidate=self.candidate).count(), 2)

        # Saved Jobs dashboard shows both
        dash = self.client.get(reverse("jobs:saved_job_list"))
        self.assertContains(dash, "Saved Internal Backend Role")
        self.assertContains(dash, "Saved External Cloud Role")

        # Expire external job and close internal job -> saved records stay preserved & visible
        self.external_job.status = Job.Status.EXPIRED
        self.external_job.save(update_fields=["status"])
        self.internal_job.status = Job.Status.CLOSED
        self.internal_job.save(update_fields=["status"])

        dash_after = self.client.get(reverse("jobs:saved_job_list"))
        self.assertEqual(dash_after.status_code, 200)
        self.assertContains(dash_after, "Saved External Cloud Role")
        self.assertContains(dash_after, "EXPIRED")
        self.assertContains(dash_after, "Saved Internal Backend Role")
        self.assertContains(dash_after, "CLOSED")

        # Candidate can unsave an expired bookmark anytime
        self.client.post(
            reverse("jobs:toggle_save_job", args=[self.external_job.job_id]),
            {"next": reverse("jobs:saved_job_list")},
        )
        self.assertFalse(
            SavedJob.objects.filter(candidate=self.candidate, job=self.external_job).exists()
        )
        self.assertTrue(
            SavedJob.objects.filter(candidate=self.candidate, job=self.internal_job).exists()
        )

        # Newly bookmarking a CLOSED internal job is rejected (404) and expired external cannot be re-saved
        closed_new = Job.objects.create(
            origin_type=Job.OriginType.INTERNAL,
            title="Never Active Internal",
            description="Closed.",
            job_type=Job.JobType.FULL_TIME,
            experience_level=Job.ExperienceLevel.MID_LEVEL,
            status=Job.Status.CLOSED,
        )
        InternalJob.objects.create(job=closed_new, company=self.company, posted_by=self.recruiter)
        self.assertEqual(
            self.client.post(reverse("jobs:toggle_save_job", args=[closed_new.job_id])).status_code,
            404,
        )

        self.client.post(reverse("jobs:toggle_save_job", args=[self.external_job.job_id]))
        self.assertFalse(
            SavedJob.objects.filter(candidate=self.candidate, job=self.external_job).exists()
        )
