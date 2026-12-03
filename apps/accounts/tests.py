"""Automated tests for Feature 02: Authentication & Single-Role Access Control."""

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.views import View

from apps.accounts.models import Candidate
from apps.accounts.permissions import RoleRequiredMixin, role_required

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
