"""Authorization helpers for company management and team visibility."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from apps.companies.models import Company, RecruiterEmployment


def can_manage_company(user, company):
    """
    Return True if `user` can edit `company` or view its associated team.

    Allowed:
    - Active ADMIN users (any company status).
    - Active RECRUITER users with a VERIFIED employment record on an ACTIVE company.
    """
    if not user or not user.is_authenticated or not user.is_active:
        return False

    if user.is_admin:
        return True

    if user.is_recruiter and company.company_status == Company.CompanyStatus.ACTIVE:
        return RecruiterEmployment.objects.filter(
            recruiter__user=user,
            company=company,
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
        ).exists()

    return False


class CompanyManageMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Mixin restricting a company view to ADMIN or VERIFIED recruiters of that company."""

    raise_exception = True

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect_to_login(
                self.request.get_full_path(),
                self.get_login_url(),
                self.get_redirect_field_name(),
            )
        raise PermissionDenied("You do not have permission to manage this company.")

    def test_func(self):
        company = self.get_object()
        return can_manage_company(self.request.user, company)
