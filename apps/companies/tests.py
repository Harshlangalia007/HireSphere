"""Automated tests for Feature 05: Company Management & Recruiter Associations."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Recruiter
from apps.companies.models import Company, RecruiterEmployment

User = get_user_model()


class CompanyManagementTests(TestCase):
    """Verify company directory, multi-recruiter associations, privacy, and RBAC."""

    def setUp(self):
        self.active_company = Company.objects.create(
            company_name="Nimbus Systems",
            industry="Cloud Computing",
            location="Pune, India",
            website="https://nimbus.example.com",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.other_company = Company.objects.create(
            company_name="Vertex Labs",
            industry="FinTech",
            location="Mumbai, India",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.inactive_company = Company.objects.create(
            company_name="Archived Corp",
            industry="Retail",
            location="Delhi, India",
            company_status=Company.CompanyStatus.INACTIVE,
        )

        self.candidate_user = User.objects.create_user(
            email="cand_co@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.admin_user = User.objects.create_superuser(
            email="admin_co@example.com",
            password="HireSphere!2026",
        )

        self.verified_rec_user = User.objects.create_user(
            email="verified_hr@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.verified_recruiter = Recruiter.objects.create(
            user=self.verified_rec_user,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.verified_recruiter,
            company=self.active_company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

        self.pending_rec_user = User.objects.create_user(
            email="pending_hr@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.pending_recruiter = Recruiter.objects.create(user=self.pending_rec_user)
        RecruiterEmployment.objects.create(
            recruiter=self.pending_recruiter,
            company=self.active_company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )

        self.rejected_rec_user = User.objects.create_user(
            email="rejected_hr@nimbus.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.rejected_recruiter = Recruiter.objects.create(user=self.rejected_rec_user)
        RecruiterEmployment.objects.create(
            recruiter=self.rejected_recruiter,
            company=self.active_company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.REJECTED,
        )

        self.other_verified_rec_user = User.objects.create_user(
            email="other_hr@vertex.example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.other_verified_recruiter = Recruiter.objects.create(
            user=self.other_verified_rec_user,
            approval_status=Recruiter.ApprovalStatus.APPROVED,
        )
        RecruiterEmployment.objects.create(
            recruiter=self.other_verified_recruiter,
            company=self.other_company,
            employer_name="Vertex Labs",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        )

    def test_company_directory_search_and_inactive_visibility(self):
        resp = self.client.get(reverse("companies:company_list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Nimbus Systems")
        self.assertContains(resp, "Vertex Labs")
        self.assertNotContains(resp, "Archived Corp")

        search_resp = self.client.get(reverse("companies:company_list"), {"q": "Cloud"})
        self.assertContains(search_resp, "Nimbus Systems")
        self.assertNotContains(search_resp, "Vertex Labs")

        # Admin sees inactive companies as well
        self.client.force_login(self.admin_user)
        admin_resp = self.client.get(reverse("companies:company_list"), {"status": "INACTIVE"})
        self.assertContains(admin_resp, "Archived Corp")
        self.assertNotContains(admin_resp, "Nimbus Systems")

    def test_company_detail_team_email_privacy_and_multi_recruiter_count(self):
        detail_url = reverse(
            "companies:company_detail", kwargs={"company_id": self.active_company.company_id}
        )
        inactive_url = reverse(
            "companies:company_detail", kwargs={"company_id": self.inactive_company.company_id}
        )

        # Public visitor sees verified count (1) but NO recruiter emails
        anon_resp = self.client.get(detail_url)
        self.assertEqual(anon_resp.status_code, 200)
        self.assertEqual(anon_resp.context["verified_recruiter_count"], 1)
        self.assertNotContains(anon_resp, "verified_hr@nimbus.example.com")
        self.assertNotContains(anon_resp, "pending_hr@nimbus.example.com")
        self.assertEqual(self.client.get(inactive_url).status_code, 404)

        # Candidate, pending recruiter, and unrelated recruiter cannot see team table or other emails
        for viewer in (self.candidate_user, self.pending_rec_user, self.other_verified_rec_user):
            self.client.force_login(viewer)
            resp = self.client.get(detail_url)
            self.assertEqual(resp.status_code, 200)
            self.assertIsNone(resp.context["team_employments"])
            self.assertNotContains(resp, "Associated Recruiters")
            self.assertNotContains(resp, "verified_hr@nimbus.example.com")
            self.assertNotContains(resp, "rejected_hr@nimbus.example.com")
            if viewer != self.pending_rec_user:
                self.assertNotContains(resp, "pending_hr@nimbus.example.com")
            self.assertEqual(self.client.get(inactive_url).status_code, 404)

        # Verified recruiter of Nimbus Systems and Admin CAN see all 3 associated recruiters
        for authorized in (self.verified_rec_user, self.admin_user):
            self.client.force_login(authorized)
            resp = self.client.get(detail_url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, "verified_hr@nimbus.example.com")
            self.assertContains(resp, "pending_hr@nimbus.example.com")
            self.assertContains(resp, "rejected_hr@nimbus.example.com")

        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.get(inactive_url).status_code, 200)

    def test_company_edit_authorization_and_duplicate_guard(self):
        edit_url = reverse(
            "companies:company_edit", kwargs={"company_id": self.active_company.company_id}
        )

        # Anonymous redirected to login
        self.assertEqual(self.client.get(edit_url).status_code, 302)

        # Unauthorized users receive 403
        for blocked_user in (
            self.candidate_user,
            self.pending_rec_user,
            self.rejected_rec_user,
            self.other_verified_rec_user,
        ):
            self.client.force_login(blocked_user)
            self.assertEqual(self.client.get(edit_url).status_code, 403)
            self.assertEqual(
                self.client.post(edit_url, {"company_name": "Hacked Name"}).status_code,
                403,
            )

        # Verified recruiter of Nimbus Systems can edit details, not company_status
        self.client.force_login(self.verified_rec_user)
        dup_resp = self.client.post(edit_url, {"company_name": "vertex labs"})
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, "already exists")

        ok_resp = self.client.post(
            edit_url,
            {
                "company_name": "Nimbus Systems",
                "industry": "Cloud & DevOps",
                "location": "Pune, Maharashtra",
                "website": "https://nimbus-cloud.example.com",
                "company_status": "INACTIVE",  # Ignored for non-admin
            },
        )
        self.assertRedirects(
            ok_resp,
            reverse(
                "companies:company_detail",
                kwargs={"company_id": self.active_company.company_id},
            ),
        )
        self.active_company.refresh_from_db()
        self.assertEqual(self.active_company.industry, "Cloud & DevOps")
        self.assertEqual(self.active_company.company_status, Company.CompanyStatus.ACTIVE)

    def test_admin_create_and_non_destructive_toggle_status(self):
        create_url = reverse("companies:company_create")
        toggle_url = reverse(
            "companies:company_toggle_status",
            kwargs={"company_id": self.active_company.company_id},
        )

        for non_admin in (self.candidate_user, self.verified_rec_user):
            self.client.force_login(non_admin)
            self.assertEqual(self.client.get(create_url).status_code, 403)
            self.assertEqual(self.client.post(toggle_url).status_code, 403)

        self.client.force_login(self.admin_user)
        # GET on toggle is not allowed
        self.assertEqual(self.client.get(toggle_url).status_code, 405)

        # Create a new company
        create_resp = self.client.post(
            create_url,
            {
                "company_name": "Solaris Data",
                "industry": "Analytics",
                "location": "Hyderabad",
                "website": "https://solaris.example.com",
                "company_status": Company.CompanyStatus.ACTIVE,
            },
        )
        created = Company.objects.get(company_name="Solaris Data")
        self.assertRedirects(
            create_resp,
            reverse("companies:company_detail", kwargs={"company_id": created.company_id}),
        )

        # Deactivating Nimbus Systems preserves all 3 recruiter_employments
        toggle_resp = self.client.post(toggle_url)
        self.assertRedirects(
            toggle_resp,
            reverse(
                "companies:company_detail",
                kwargs={"company_id": self.active_company.company_id},
            ),
        )
        self.active_company.refresh_from_db()
        self.assertEqual(self.active_company.company_status, Company.CompanyStatus.INACTIVE)
        self.assertEqual(
            RecruiterEmployment.objects.filter(company=self.active_company).count(), 3
        )

    def test_employment_submit_prefills_active_company_only(self):
        self.client.force_login(self.other_verified_rec_user)
        submit_url = reverse("accounts:recruiter_employment_submit")

        valid_resp = self.client.get(submit_url, {"company": self.active_company.company_id})
        self.assertEqual(valid_resp.status_code, 200)
        self.assertEqual(
            valid_resp.context["form"].initial.get("existing_company"),
            self.active_company,
        )

        invalid_resp = self.client.get(submit_url, {"company": "not-an-id"})
        self.assertEqual(invalid_resp.status_code, 200)
        self.assertNotIn("existing_company", invalid_resp.context["form"].initial)

        inactive_resp = self.client.get(
            submit_url, {"company": self.inactive_company.company_id}
        )
        self.assertEqual(inactive_resp.status_code, 200)
        self.assertNotIn("existing_company", inactive_resp.context["form"].initial)
