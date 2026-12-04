"""Authorization mixins for verified recruiters and internal job ownership."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from apps.accounts.verification import can_post_internal_jobs, get_verified_company
from apps.jobs.models import Job


class VerifiedRecruiterMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Restrict access to approved recruiters with an active verified company."""

    raise_exception = True

    def handle_no_permission(self):
        if not self.request.user.is_authenticated:
            return redirect_to_login(
                self.request.get_full_path(),
                self.get_login_url(),
                self.get_redirect_field_name(),
            )
        raise PermissionDenied(
            "Only verified and approved recruiters can manage internal job postings."
        )

    def test_func(self):
        return can_post_internal_jobs(self.request.user)


class InternalJobOwnerMixin(VerifiedRecruiterMixin):
    """Restrict access strictly to the owning verified recruiter of an internal job."""

    def test_func(self):
        if not super().test_func():
            return False

        job = self.get_object()
        if job.origin_type != Job.OriginType.INTERNAL or not hasattr(job, "internal_detail"):
            return False

        internal = job.internal_detail
        if internal.posted_by.user_id != self.request.user.user_id:
            return False

        verified_company = get_verified_company(internal.posted_by)
        return verified_company is not None and verified_company.company_id == internal.company_id
