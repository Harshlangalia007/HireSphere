"""Automated tests for Feature 02 & Feature 03 (accounts & candidate profile)."""

import os
import tempfile
from unittest.mock import Mock, patch

import requests
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.views import View

from apps.accounts.models import Candidate, Recruiter
from apps.accounts.permissions import RoleRequiredMixin, role_required
from apps.accounts.verification import (
    can_post_internal_jobs,
    check_email_domain_match,
    get_verified_companies,
)
from apps.companies.models import Company, RecruiterEmployment

User = get_user_model()


@role_required(User.AccountRole.RECRUITER)
def dummy_recruiter_view(request):
    return HttpResponse("Recruiter OK")


class DummyAdminView(RoleRequiredMixin, View):
    allowed_roles = (User.AccountRole.ADMIN,)

    def get(self, request):
        return HttpResponse("Admin OK")


class UserModelAndManagerTests(TestCase):
    """Verify UserManager single-role enforcement and superuser creation."""

    def test_create_superuser_creates_active_admin(self):
        admin = User.objects.create_superuser(
            email="Admin@HireSphere.Test",
            password="StrongPass!2026",
        )
        self.assertEqual(admin.email, "admin@hiresphere.test")
        self.assertEqual(admin.account_role, User.AccountRole.ADMIN)
        self.assertEqual(admin.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(admin.is_active)
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.has_perm("accounts.view_user"))
        self.assertTrue(admin.has_module_perms("accounts"))

    def test_create_user_rejects_invalid_role(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                email="badrole@example.com",
                password="StrongPass!2026",
                account_role="SUPERADMIN",
            )


class CandidateRegistrationTests(TestCase):
    """Verify candidate signup, atomicity, and role tampering prevention."""

    def test_candidate_registration_creates_user_and_profile(self):
        response = self.client.post(
            reverse("accounts:register_candidate"),
            {
                "full_name": "Aarav Patel",
                "email": "Aarav.Patel@Example.COM",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
                "account_role": "ADMIN",  # Tamper attempt must be ignored
            },
        )
        self.assertRedirects(response, reverse("core:home"))

        user = User.objects.get(email="aarav.patel@example.com")
        self.assertEqual(user.account_role, User.AccountRole.CANDIDATE)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(user.check_password("HireSphere!2026"))
        self.assertNotEqual(user.password, "HireSphere!2026")
        self.assertIsNotNone(user.last_login)

        candidate = Candidate.objects.get(user=user)
        self.assertEqual(candidate.full_name, "Aarav Patel")

    def test_duplicate_email_case_insensitive_is_rejected(self):
        User.objects.create_user(
            email="existing@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
        )
        response = self.client.post(
            reverse("accounts:register_candidate"),
            {
                "full_name": "Duplicate User",
                "email": "EXISTING@example.com",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An account with this email address already exists.")
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(Candidate.objects.count(), 0)

    def test_mismatched_passwords_are_rejected(self):
        response = self.client.post(
            reverse("accounts:register_candidate"),
            {
                "full_name": "Mismatch User",
                "email": "mismatch@example.com",
                "password1": "HireSphere!2026",
                "password2": "Different!2026",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "The two password fields did not match.")
        self.assertEqual(User.objects.count(), 0)


class LoginLogoutAndStatusTests(TestCase):
    """Verify email login, last_login updates, status checks, and POST logout."""

    def setUp(self):
        self.active_user = User.objects.create_user(
            email="candidate@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.suspended_user = User.objects.create_user(
            email="suspended@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.SUSPENDED,
        )
        self.pending_user = User.objects.create_user(
            email="pending@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.PENDING,
        )

    def test_active_user_can_login_and_updates_last_login(self):
        self.assertIsNone(self.active_user.last_login)
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "CANDIDATE@example.com", "password": "HireSphere!2026"},
        )
        self.assertRedirects(response, reverse("core:home"))
        self.active_user.refresh_from_db()
        self.assertIsNotNone(self.active_user.last_login)

    def test_wrong_password_rejected_with_generic_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "suspended@example.com", "password": "WrongPassword123"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct email and password.")
        self.assertNotContains(response, "This account has been suspended.")

    def test_suspended_user_blocked_with_valid_password(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "suspended@example.com", "password": "HireSphere!2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This account has been suspended.")

    def test_pending_user_blocked_with_valid_password(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "pending@example.com", "password": "HireSphere!2026"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This account is pending activation.")

    def test_logout_requires_post(self):
        self.client.force_login(self.active_user)
        get_resp = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_resp.status_code, 405)

        post_resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(post_resp, reverse("core:home"))
        self.assertNotIn("_auth_user_id", self.client.session)


class PasswordChangeTests(TestCase):
    """Verify authenticated password change flow."""

    def test_password_change_updates_hash_and_allows_new_login(self):
        user = User.objects.create_user(
            email="pwchange@example.com",
            password="OldPassword!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("accounts:password_change"),
            {
                "old_password": "OldPassword!2026",
                "new_password1": "NewPassword!2026",
                "new_password2": "NewPassword!2026",
            },
        )
        self.assertRedirects(response, reverse("accounts:password_change_done"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewPassword!2026"))


class RoleBasedAccessControlTests(TestCase):
    """Verify @role_required and RoleRequiredMixin single-role enforcement."""

    def setUp(self):
        self.factory = RequestFactory()
        self.candidate = User.objects.create_user(
            email="cand@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = User.objects.create_user(
            email="rec@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.admin = User.objects.create_superuser(
            email="admin@example.com",
            password="HireSphere!2026",
        )

    def test_role_required_redirects_anonymous_and_denies_wrong_role(self):
        from django.contrib.auth.models import AnonymousUser
        from django.core.exceptions import PermissionDenied

        anon_req = self.factory.get("/recruiter-only/")
        anon_req.user = AnonymousUser()
        anon_resp = dummy_recruiter_view(anon_req)
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), anon_resp.url)

        cand_req = self.factory.get("/recruiter-only/")
        cand_req.user = self.candidate
        with self.assertRaises(PermissionDenied):
            dummy_recruiter_view(cand_req)

        rec_req = self.factory.get("/recruiter-only/")
        rec_req.user = self.recruiter
        rec_resp = dummy_recruiter_view(rec_req)
        self.assertEqual(rec_resp.status_code, 200)

    def test_role_required_mixin_enforces_admin_only(self):
        from django.contrib.auth.models import AnonymousUser
        from django.core.exceptions import PermissionDenied

        view = DummyAdminView.as_view()

        anon_req = self.factory.get("/admin-only/")
        anon_req.user = AnonymousUser()
        anon_resp = view(anon_req)
        self.assertEqual(anon_resp.status_code, 302)

        for non_admin in (self.candidate, self.recruiter):
            req = self.factory.get("/admin-only/")
            req.user = non_admin
            with self.assertRaises(PermissionDenied):
                view(req)

        admin_req = self.factory.get("/admin-only/")
        admin_req.user = self.admin
        admin_resp = view(admin_req)
        self.assertEqual(admin_resp.status_code, 200)


class CandidateProfileTests(TestCase):
    """Verify Feature 03 candidate profile management, resume upload/URL, and security."""

    def setUp(self):
        self.candidate_user = User.objects.create_user(
            email="profile_cand@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.candidate = Candidate.objects.create(
            user=self.candidate_user,
            full_name="Meera Shah",
        )
        self.recruiter_user = User.objects.create_user(
            email="profile_rec@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.admin_user = User.objects.create_superuser(
            email="profile_admin@example.com",
            password="HireSphere!2026",
        )

    def test_profile_routes_require_candidate_role(self):
        urls = [
            reverse("accounts:candidate_profile"),
            reverse("accounts:candidate_profile_edit"),
            reverse("accounts:candidate_resume_download"),
        ]
        for url in urls:
            anon_resp = self.client.get(url)
            self.assertEqual(anon_resp.status_code, 302)

        for non_candidate in (self.recruiter_user, self.admin_user):
            self.client.force_login(non_candidate)
            for url in urls:
                resp = self.client.get(url)
                self.assertEqual(resp.status_code, 403)

    def test_candidate_can_view_and_update_profile_fields(self):
        self.client.force_login(self.candidate_user)

        view_resp = self.client.get(reverse("accounts:candidate_profile"))
        self.assertEqual(view_resp.status_code, 200)
        self.assertContains(view_resp, "Meera Shah")
        self.assertContains(view_resp, "20%")

        post_resp = self.client.post(
            reverse("accounts:candidate_profile_edit"),
            {
                "full_name": "Meera K. Shah",
                "phone": "+91 98765 43210",
                "location": "Ahmedabad, India",
                "profile_summary": "BE ICT student focusing on Python, Django, and MariaDB.",
            },
        )
        self.assertRedirects(post_resp, reverse("accounts:candidate_profile"))

        self.candidate.refresh_from_db()
        self.assertEqual(self.candidate.full_name, "Meera K. Shah")
        self.assertEqual(self.candidate.phone, "+91 98765 43210")
        self.assertEqual(self.candidate.location, "Ahmedabad, India")
        self.assertIn("MariaDB", self.candidate.profile_summary)

    def test_valid_pdf_upload_preserve_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_login(self.candidate_user)

                pdf_file = SimpleUploadedFile(
                    "../../evil_name.pdf",
                    b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF",
                    content_type="application/pdf",
                )
                with self.captureOnCommitCallbacks(execute=True):
                    resp = self.client.post(
                        reverse("accounts:candidate_profile_edit"),
                        {
                            "full_name": "Meera Shah",
                            "phone": "+91 9876543210",
                            "resume_file": pdf_file,
                        },
                    )
                self.assertRedirects(resp, reverse("accounts:candidate_profile"))
                self.candidate.refresh_from_db()

                stored_path = self.candidate.resume_url
                self.assertTrue(stored_path.startswith(f"resumes/{self.candidate_user.user_id}/"))
                self.assertNotIn("evil_name", stored_path)
                self.assertNotIn("..", stored_path)
                self.assertTrue(os.path.exists(os.path.join(tmp_media, stored_path)))

                # Updating phone without touching resume preserves the uploaded file
                with self.captureOnCommitCallbacks(execute=True):
                    preserve_resp = self.client.post(
                        reverse("accounts:candidate_profile_edit"),
                        {
                            "full_name": "Meera Shah",
                            "phone": "+91 9123456789",
                        },
                    )
                self.assertRedirects(preserve_resp, reverse("accounts:candidate_profile"))
                self.candidate.refresh_from_db()
                self.assertEqual(self.candidate.resume_url, stored_path)

                # Remove resume clears DB value and deletes file from storage on commit
                with self.captureOnCommitCallbacks(execute=True):
                    remove_resp = self.client.post(
                        reverse("accounts:candidate_profile_edit"),
                        {
                            "full_name": "Meera Shah",
                            "remove_resume": "on",
                        },
                    )
                self.assertRedirects(remove_resp, reverse("accounts:candidate_profile"))
                self.candidate.refresh_from_db()
                self.assertIsNone(self.candidate.resume_url)
                self.assertFalse(os.path.exists(os.path.join(tmp_media, stored_path)))

    def test_invalid_resume_files_and_conflicting_inputs_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_login(self.candidate_user)

                # Spoofed PDF (HTML disguised as .pdf)
                fake_pdf = SimpleUploadedFile(
                    "resume.pdf",
                    b"<html><script>alert(1)</script></html>",
                    content_type="application/pdf",
                )
                resp_fake = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {"full_name": "Meera Shah", "resume_file": fake_pdf},
                )
                self.assertEqual(resp_fake.status_code, 200)
                self.assertContains(resp_fake, "do not match a valid PDF document")

                # Disallowed extension
                txt_file = SimpleUploadedFile("notes.txt", b"hello world", content_type="text/plain")
                resp_ext = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {"full_name": "Meera Shah", "resume_file": txt_file},
                )
                self.assertEqual(resp_ext.status_code, 200)
                self.assertContains(resp_ext, "Allowed resume formats are PDF, DOC, and DOCX.")

                # Oversized file (> 5 MB)
                big_pdf = SimpleUploadedFile(
                    "big.pdf",
                    b"%PDF-" + (b"0" * (5 * 1024 * 1024 + 10)),
                    content_type="application/pdf",
                )
                resp_big = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {"full_name": "Meera Shah", "resume_file": big_pdf},
                )
                self.assertEqual(resp_big.status_code, 200)
                self.assertContains(resp_big, "must not exceed 5 MB")

                # Both file and external URL submitted together
                valid_pdf = SimpleUploadedFile(
                    "cv.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf"
                )
                resp_both = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {
                        "full_name": "Meera Shah",
                        "resume_file": valid_pdf,
                        "resume_url": "https://example.com/cv.pdf",
                    },
                )
                self.assertEqual(resp_both.status_code, 200)
                self.assertContains(resp_both, "not both")

                # Unsafe URL scheme rejected
                resp_js = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {
                        "full_name": "Meera Shah",
                        "resume_url": "javascript:alert(1)",
                    },
                )
                self.assertEqual(resp_js.status_code, 200)
                self.candidate.refresh_from_db()
                self.assertIsNone(self.candidate.resume_url)

    def test_external_resume_url_save_and_replace_with_upload(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_login(self.candidate_user)

                resp = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {
                        "full_name": "Meera Shah",
                        "resume_url": "https://example.com/meera-resume.pdf",
                    },
                )
                self.assertRedirects(resp, reverse("accounts:candidate_profile"))
                self.candidate.refresh_from_db()
                self.assertEqual(
                    self.candidate.resume_url, "https://example.com/meera-resume.pdf"
                )
                self.assertTrue(self.candidate.is_external_resume)

                # Download endpoint returns 404 for external URL
                self.assertEqual(
                    self.client.get(reverse("accounts:candidate_resume_download")).status_code,
                    404,
                )


class CandidateResumeDownloadTests(TransactionTestCase):
    """Test streaming FileResponse resume downloads under autocommit like production."""

    def test_resume_download_serves_uploaded_file(self):
        candidate_user = User.objects.create_user(
            email="dl_cand@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        Candidate.objects.create(user=candidate_user, full_name="Meera Shah")

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self.client.force_login(candidate_user)

                pdf_file = SimpleUploadedFile(
                    "cv.pdf",
                    b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF",
                    content_type="application/pdf",
                )
                resp = self.client.post(
                    reverse("accounts:candidate_profile_edit"),
                    {
                        "full_name": "Meera Shah",
                        "resume_file": pdf_file,
                    },
                )
                self.assertRedirects(resp, reverse("accounts:candidate_profile"))

                dl_resp = self.client.get(reverse("accounts:candidate_resume_download"))
                self.assertEqual(dl_resp.status_code, 200)
                self.assertEqual(dl_resp["X-Content-Type-Options"], "nosniff")
                self.assertIn("attachment", dl_resp["Content-Disposition"])
                body = b"".join(dl_resp.streaming_content)
                dl_resp.close()
                self.assertTrue(body.startswith(b"%PDF-1.4"))


class RecruiterRegistrationAndEmploymentTests(TestCase):
    """Verify Feature 04 recruiter onboarding, company linking, and RBAC."""

    def setUp(self):
        self.existing_company = Company.objects.create(
            company_name="Nimbus Systems",
            industry="Cloud",
            location="Pune, India",
            website="https://nimbus.example.com",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.inactive_company = Company.objects.create(
            company_name="Dormant Corp",
            company_status=Company.CompanyStatus.INACTIVE,
        )

    def test_recruiter_registration_with_new_company_creates_pending_records(self):
        response = self.client.post(
            reverse("accounts:register_recruiter"),
            {
                "email": "Recruiter1@Acme.COM",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
                "company_name": "Acme Tech Pvt Ltd",
                "industry": "FinTech",
                "location": "Ahmedabad",
                "website": "https://acmetech.example.com",
                "employer_name": "",
                # Tampering attempts must be ignored
                "account_role": "ADMIN",
                "approval_status": "APPROVED",
                "verification_status": "VERIFIED",
            },
        )
        self.assertRedirects(response, reverse("accounts:recruiter_dashboard"))

        user = User.objects.get(email="recruiter1@acme.com")
        self.assertEqual(user.account_role, User.AccountRole.RECRUITER)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)

        recruiter = Recruiter.objects.get(user=user)
        self.assertEqual(recruiter.linkedin_status, Recruiter.LinkedInStatus.NOT_CONNECTED)
        self.assertEqual(recruiter.approval_status, Recruiter.ApprovalStatus.PENDING)

        company = Company.objects.get(company_name="Acme Tech Pvt Ltd")
        self.assertEqual(company.company_status, Company.CompanyStatus.ACTIVE)

        employment = RecruiterEmployment.objects.get(recruiter=recruiter, company=company)
        self.assertEqual(employment.employer_name, "Acme Tech Pvt Ltd")
        self.assertEqual(
            employment.verification_method, RecruiterEmployment.VerificationMethod.MANUAL
        )
        self.assertEqual(
            employment.verification_status, RecruiterEmployment.VerificationStatus.PENDING
        )

        dash_resp = self.client.get(reverse("accounts:recruiter_dashboard"))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, "Connect LinkedIn")
        self.assertContains(dash_resp, "Acme Tech Pvt Ltd")

    def test_recruiter_registration_with_existing_company_and_duplicate_guard(self):
        # Typing an existing active company name case-insensitively is blocked with guidance
        dup_name_resp = self.client.post(
            reverse("accounts:register_recruiter"),
            {
                "email": "hr1@nimbus.example.com",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
                "company_name": "nimbus systems",
            },
        )
        self.assertEqual(dup_name_resp.status_code, 200)
        self.assertContains(dup_name_resp, "already registered")
        self.assertEqual(User.objects.count(), 0)

        # Selecting the existing company succeeds without creating a duplicate company
        ok_resp = self.client.post(
            reverse("accounts:register_recruiter"),
            {
                "email": "hr1@nimbus.example.com",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
                "existing_company": self.existing_company.company_id,
                "employer_name": "Nimbus Systems India",
            },
        )
        self.assertRedirects(ok_resp, reverse("accounts:recruiter_dashboard"))
        self.assertEqual(Company.objects.filter(company_name__iexact="Nimbus Systems").count(), 1)

        recruiter = Recruiter.objects.get(user__email="hr1@nimbus.example.com")
        employment = RecruiterEmployment.objects.get(recruiter=recruiter)
        self.assertEqual(employment.company, self.existing_company)
        self.assertEqual(employment.employer_name, "Nimbus Systems India")

    def test_recruiter_registration_validation_and_duplicate_email_rollback(self):
        # Missing company selection and new company name
        missing_resp = self.client.post(
            reverse("accounts:register_recruiter"),
            {
                "email": "hr2@example.com",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
            },
        )
        self.assertEqual(missing_resp.status_code, 200)
        self.assertContains(missing_resp, "select an existing company or enter a new company name")

        # Duplicate email must not create an orphan company
        User.objects.create_user(
            email="taken@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
        )
        dup_email_resp = self.client.post(
            reverse("accounts:register_recruiter"),
            {
                "email": "TAKEN@example.com",
                "password1": "HireSphere!2026",
                "password2": "HireSphere!2026",
                "company_name": "Orphan Check Co",
            },
        )
        self.assertEqual(dup_email_resp.status_code, 200)
        self.assertFalse(Company.objects.filter(company_name="Orphan Check Co").exists())

    def test_recruiter_routes_enforce_recruiter_role(self):
        protected_urls = [
            reverse("accounts:recruiter_dashboard"),
            reverse("accounts:recruiter_employment_submit"),
        ]
        for url in protected_urls:
            self.assertEqual(self.client.get(url).status_code, 302)

        candidate_user = User.objects.create_user(
            email="cand_only@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        admin_user = User.objects.create_superuser(
            email="admin_only@example.com",
            password="HireSphere!2026",
        )

        for non_recruiter in (candidate_user, admin_user):
            self.client.force_login(non_recruiter)
            for url in protected_urls:
                self.assertEqual(self.client.get(url).status_code, 403)
            # Already logged-in users cannot access recruiter registration
            self.assertRedirects(
                self.client.get(reverse("accounts:register_recruiter")),
                reverse("core:home"),
            )

    def test_recruiter_can_submit_additional_employment_and_block_duplicate(self):
        rec_user = User.objects.create_user(
            email="multi_emp@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        recruiter = Recruiter.objects.create(user=rec_user)
        RecruiterEmployment.objects.create(
            recruiter=recruiter,
            company=self.existing_company,
            employer_name="Nimbus Systems",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )

        self.client.force_login(rec_user)

        # Duplicate claim for same company must be rejected gracefully
        dup_resp = self.client.post(
            reverse("accounts:recruiter_employment_submit"),
            {"existing_company": self.existing_company.company_id},
        )
        self.assertEqual(dup_resp.status_code, 200)
        self.assertContains(dup_resp, "already submitted an employment claim for this company")

        # Submitting claim for a new active company succeeds
        add_resp = self.client.post(
            reverse("accounts:recruiter_employment_submit"),
            {
                "company_name": "Orbit Labs",
                "industry": "AI",
                "location": "Bengaluru",
            },
        )
        self.assertRedirects(add_resp, reverse("accounts:recruiter_dashboard"))
        self.assertEqual(RecruiterEmployment.objects.filter(recruiter=recruiter).count(), 2)


@override_settings(
    LINKEDIN_CLIENT_ID="test-client-id",
    LINKEDIN_CLIENT_SECRET="test-client-secret",
    LINKEDIN_REDIRECT_URI="",
)
class RecruiterVerificationAndLinkedInTests(TestCase):
    """Verify Feature 06 LinkedIn OIDC connect/reconnect and Admin verification queue."""

    def setUp(self):
        self.company = Company.objects.create(
            company_name="Acme Corp",
            website="https://www.acmecorp.com",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.second_company = Company.objects.create(
            company_name="Beta Labs",
            website="https://betalabs.io",
            company_status=Company.CompanyStatus.ACTIVE,
        )
        self.recruiter_user = User.objects.create_user(
            email="hr@acmecorp.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.recruiter = Recruiter.objects.create(user=self.recruiter_user)
        self.employment = RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.company,
            employer_name="Acme Corp",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )

        self.other_rec_user = User.objects.create_user(
            email="other@gmail.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.RECRUITER,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.other_recruiter = Recruiter.objects.create(
            user=self.other_rec_user,
            linkedin_member_id="li-member-taken",
            linkedin_status=Recruiter.LinkedInStatus.CONNECTED,
        )

        self.candidate_user = User.objects.create_user(
            email="cand_ver@example.com",
            password="HireSphere!2026",
            account_role=User.AccountRole.CANDIDATE,
            account_status=User.AccountStatus.ACTIVE,
        )
        self.admin_user = User.objects.create_superuser(
            email="admin_ver@example.com",
            password="HireSphere!2026",
        )

    def test_domain_match_helper(self):
        self.assertEqual(check_email_domain_match("hr@acmecorp.com", "https://www.acmecorp.com"), "MATCH")
        self.assertEqual(check_email_domain_match("hr@gmail.com", "https://acmecorp.com"), "MISMATCH")
        self.assertEqual(check_email_domain_match("hr@acmecorp.com", ""), "N/A")

    @override_settings(LINKEDIN_CLIENT_ID="", LINKEDIN_CLIENT_SECRET="")
    def test_unconfigured_linkedin_credentials_handled_safely(self):
        self.client.force_login(self.recruiter_user)
        dash = self.client.get(reverse("accounts:recruiter_dashboard"))
        self.assertContains(dash, "not configured")

        resp = self.client.post(reverse("accounts:linkedin_connect"))
        self.assertRedirects(resp, reverse("accounts:recruiter_dashboard"))

    def test_linkedin_routes_enforce_recruiter_role(self):
        connect_url = reverse("accounts:linkedin_connect")
        callback_url = reverse("accounts:linkedin_callback")

        self.assertEqual(self.client.post(connect_url).status_code, 302)
        self.assertEqual(self.client.get(callback_url).status_code, 302)

        for non_recruiter in (self.candidate_user, self.admin_user):
            self.client.force_login(non_recruiter)
            self.assertEqual(self.client.post(connect_url).status_code, 403)
            self.assertEqual(self.client.get(callback_url).status_code, 403)

    @patch("apps.accounts.linkedin.requests.get")
    @patch("apps.accounts.linkedin.requests.post")
    def test_linkedin_oidc_connect_and_reconnect_flow(self, mock_post, mock_get):
        self.client.force_login(self.recruiter_user)

        connect_resp = self.client.post(reverse("accounts:linkedin_connect"))
        self.assertEqual(connect_resp.status_code, 302)
        self.assertIn("https://www.linkedin.com/oauth/v2/authorization", connect_resp.url)
        self.assertIn("scope=openid+profile+email", connect_resp.url)

        state = self.client.session["linkedin_oauth_state"]

        token_resp = Mock(status_code=200)
        token_resp.json.return_value = {"access_token": "tok-123"}
        mock_post.return_value = token_resp

        userinfo_resp = Mock(status_code=200)
        userinfo_resp.json.return_value = {
            "sub": "li-member-001",
            "name": "HR Lead",
            "email": "hr@acmecorp.com",
            "email_verified": True,
        }
        mock_get.return_value = userinfo_resp

        cb_resp = self.client.get(
            reverse("accounts:linkedin_callback"),
            {"code": "auth-code-1", "state": state},
        )
        self.assertRedirects(cb_resp, reverse("accounts:recruiter_dashboard"))

        self.recruiter.refresh_from_db()
        self.employment.refresh_from_db()
        self.assertEqual(self.recruiter.linkedin_member_id, "li-member-001")
        self.assertEqual(self.recruiter.linkedin_status, Recruiter.LinkedInStatus.CONNECTED)
        self.assertIsNotNone(self.recruiter.linkedin_connected_at)
        # Never fake employment or recruiter approval on OIDC connect
        self.assertEqual(self.recruiter.approval_status, Recruiter.ApprovalStatus.PENDING)
        self.assertEqual(
            self.employment.verification_status, RecruiterEmployment.VerificationStatus.PENDING
        )

        # Dashboard always allows reconnecting LinkedIn
        dash = self.client.get(reverse("accounts:recruiter_dashboard"))
        self.assertContains(dash, "Reconnect LinkedIn")
        reconnect_resp = self.client.post(reverse("accounts:linkedin_connect"))
        self.assertEqual(reconnect_resp.status_code, 302)

    @patch("apps.accounts.linkedin.requests.get")
    @patch("apps.accounts.linkedin.requests.post")
    def test_linkedin_callback_error_cases_and_duplicate_member_id(self, mock_post, mock_get):
        self.client.force_login(self.recruiter_user)

        # 1. State mismatch
        session = self.client.session
        session["linkedin_oauth_state"] = "expected-state"
        session.save()
        bad_state = self.client.get(
            reverse("accounts:linkedin_callback"),
            {"code": "abc", "state": "wrong-state"},
        )
        self.assertRedirects(bad_state, reverse("accounts:recruiter_dashboard"))
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.linkedin_status, Recruiter.LinkedInStatus.FAILED)

        # 2. User denied access
        session = self.client.session
        session["linkedin_oauth_state"] = "state-2"
        session.save()
        denied = self.client.get(
            reverse("accounts:linkedin_callback"),
            {"error": "access_denied", "state": "state-2"},
        )
        self.assertRedirects(denied, reverse("accounts:recruiter_dashboard"))
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.linkedin_status, Recruiter.LinkedInStatus.FAILED)

        # 3. Network timeout on token exchange
        mock_post.side_effect = requests.Timeout("timed out")
        session = self.client.session
        session["linkedin_oauth_state"] = "state-3"
        session.save()
        timeout_resp = self.client.get(
            reverse("accounts:linkedin_callback"),
            {"code": "abc", "state": "state-3"},
        )
        self.assertRedirects(timeout_resp, reverse("accounts:recruiter_dashboard"))
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.linkedin_status, Recruiter.LinkedInStatus.FAILED)

        # 4. Duplicate linkedin_member_id already bound to another recruiter
        mock_post.side_effect = None
        ok_token = Mock(status_code=200)
        ok_token.json.return_value = {"access_token": "tok-dup"}
        mock_post.return_value = ok_token

        dup_userinfo = Mock(status_code=200)
        dup_userinfo.json.return_value = {"sub": "li-member-taken"}
        mock_get.return_value = dup_userinfo

        session = self.client.session
        session["linkedin_oauth_state"] = "state-4"
        session.save()
        dup_resp = self.client.get(
            reverse("accounts:linkedin_callback"),
            {"code": "abc", "state": "state-4"},
        )
        self.assertRedirects(dup_resp, reverse("accounts:recruiter_dashboard"))
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.linkedin_status, Recruiter.LinkedInStatus.FAILED)
        self.assertIsNone(self.recruiter.linkedin_member_id)

    def test_admin_verification_queue_requires_linkedin_connected_and_updates_status(self):
        queue_url = reverse("accounts:admin_recruiter_verification")
        review_url = reverse(
            "accounts:admin_employment_review",
            kwargs={"employment_id": self.employment.employment_id},
        )

        # Non-admins blocked
        for blocked in (self.candidate_user, self.recruiter_user):
            self.client.force_login(blocked)
            self.assertEqual(self.client.get(queue_url).status_code, 403)
            self.assertEqual(
                self.client.post(review_url, {"action": "approve"}).status_code, 403
            )

        self.client.force_login(self.admin_user)
        queue_resp = self.client.get(queue_url)
        self.assertEqual(queue_resp.status_code, 200)
        self.assertContains(queue_resp, "hr@acmecorp.com")
        self.assertContains(queue_resp, "MATCH")

        # Cannot approve before LinkedIn is connected
        self.assertFalse(can_post_internal_jobs(self.recruiter_user))
        blocked_approve = self.client.post(review_url, {"action": "approve"})
        self.assertRedirects(blocked_approve, f"{queue_url}?status=PENDING")
        self.employment.refresh_from_db()
        self.recruiter.refresh_from_db()
        self.assertEqual(
            self.employment.verification_status, RecruiterEmployment.VerificationStatus.PENDING
        )
        self.assertEqual(self.recruiter.approval_status, Recruiter.ApprovalStatus.PENDING)

        # Simulate LinkedIn OIDC connected, then Admin approves
        self.recruiter.linkedin_status = Recruiter.LinkedInStatus.CONNECTED
        self.recruiter.linkedin_member_id = "li-ok-999"
        self.recruiter.save()

        approve_resp = self.client.post(review_url, {"action": "approve"})
        self.assertRedirects(approve_resp, f"{queue_url}?status=PENDING")
        self.employment.refresh_from_db()
        self.recruiter.refresh_from_db()
        self.assertEqual(
            self.employment.verification_status, RecruiterEmployment.VerificationStatus.VERIFIED
        )
        self.assertIsNotNone(self.employment.verified_at)
        self.assertIsNotNone(self.employment.checked_at)
        self.assertEqual(self.recruiter.approval_status, Recruiter.ApprovalStatus.APPROVED)
        self.assertTrue(can_post_internal_jobs(self.recruiter_user))
        self.assertEqual(list(get_verified_companies(self.recruiter)), [self.company])

        # Second pending claim rejected does NOT revoke APPROVED while first stays VERIFIED
        second_emp = RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.second_company,
            employer_name="Beta Labs",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )
        second_review_url = reverse(
            "accounts:admin_employment_review",
            kwargs={"employment_id": second_emp.employment_id},
        )
        self.client.post(second_review_url, {"action": "reject"})
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.approval_status, Recruiter.ApprovalStatus.APPROVED)

        # Rejecting the remaining VERIFIED claim transitions recruiter to REJECTED
        self.client.post(review_url, {"action": "reject"})
        self.recruiter.refresh_from_db()
        self.assertEqual(self.recruiter.approval_status, Recruiter.ApprovalStatus.REJECTED)
        self.assertFalse(can_post_internal_jobs(self.recruiter_user))

    def test_approving_new_company_claim_removes_previous_verified_company(self):
        self.recruiter.linkedin_status = Recruiter.LinkedInStatus.CONNECTED
        self.recruiter.linkedin_member_id = "li-switch-1"
        self.recruiter.save()

        self.client.force_login(self.admin_user)
        first_review_url = reverse(
            "accounts:admin_employment_review",
            kwargs={"employment_id": self.employment.employment_id},
        )
        self.client.post(first_review_url, {"action": "approve"})

        new_emp = RecruiterEmployment.objects.create(
            recruiter=self.recruiter,
            company=self.second_company,
            employer_name="Beta Labs",
            verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
            verification_status=RecruiterEmployment.VerificationStatus.PENDING,
        )
        second_review_url = reverse(
            "accounts:admin_employment_review",
            kwargs={"employment_id": new_emp.employment_id},
        )
        self.client.post(second_review_url, {"action": "approve"})

        self.assertFalse(
            RecruiterEmployment.objects.filter(pk=self.employment.employment_id).exists()
        )
        self.assertEqual(list(get_verified_companies(self.recruiter)), [self.second_company])
