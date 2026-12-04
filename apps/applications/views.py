"""Views for internal job applications, external apply redirects, and recruiter review."""

import os

from django.conf import settings
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Max
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import ListView

from apps.accounts.models import Candidate, User
from apps.accounts.permissions import RoleRequiredMixin
from apps.accounts.verification import get_verified_company
from apps.accounts.views import _is_safe_local_resume_path
from apps.applications.forms import ApplicationCreateForm, ApplicationStatusUpdateForm
from apps.applications.models import Application
from apps.jobs.aggregators.base import validate_external_url
from apps.jobs.models import InternalJob, Job
from apps.jobs.permissions import VerifiedRecruiterMixin


def _get_or_create_candidate(user):
    candidate, _ = Candidate.objects.get_or_create(
        user=user,
        defaults={"full_name": user.email.split("@")[0][:150]},
    )
    return candidate


def _is_internal_job_open(job: Job) -> bool:
    if job.origin_type != Job.OriginType.INTERNAL or not hasattr(job, "internal_detail"):
        return False
    if job.status != Job.Status.ACTIVE:
        return False
    if job.expires_at is not None and job.expires_at <= timezone.now():
        return False
    closing_date = job.internal_detail.closing_date
    if closing_date is not None and closing_date < timezone.localdate():
        return False
    return True


def _require_company_recruiter(user, internal_job: InternalJob):
    recruiter = getattr(user, "recruiter_profile", None)
    verified_company = get_verified_company(recruiter) if recruiter is not None else None
    if verified_company is None or verified_company.company_id != internal_job.company_id:
        raise PermissionDenied(
            "You can only review applicants for your current verified company."
        )
    return recruiter, verified_company


class ApplyInternalJobView(RoleRequiredMixin, View):
    """Allow an authenticated candidate with a profile resume to apply to an active internal job."""

    allowed_roles = (User.AccountRole.CANDIDATE,)

    def _load_job_and_validate(self, request, job_id):
        job = get_object_or_404(
            Job.objects.select_related("internal_detail__company", "external_detail"),
            pk=job_id,
        )
        if job.origin_type == Job.OriginType.EXTERNAL:
            messages.warning(
                request,
                "External jobs cannot receive direct HireSphere applications. Apply on the original site instead.",
            )
            return None, None, redirect("jobs:job_detail", job_id=job.job_id)

        if not _is_internal_job_open(job):
            messages.error(request, "This job is no longer accepting applications.")
            return None, None, redirect("jobs:job_detail", job_id=job.job_id)

        candidate = _get_or_create_candidate(request.user)
        if not candidate.has_resume:
            messages.warning(
                request,
                "Please upload or link a resume on your candidate profile before applying.",
            )
            profile_url = reverse("accounts:candidate_profile")
            next_url = reverse("applications:apply_internal", kwargs={"job_id": job.job_id})
            return None, None, redirect(f"{profile_url}?next={next_url}")

        return job, candidate, None

    def get(self, request, job_id, *args, **kwargs):
        job, candidate, early_response = self._load_job_and_validate(request, job_id)
        if early_response is not None:
            return early_response

        existing_active = Application.objects.filter(
            candidate=candidate,
            job=job.internal_detail,
        ).exclude(application_status=Application.ApplicationStatus.WITHDRAWN).first()

        if existing_active is not None:
            messages.info(request, "You already have an active application for this job.")
            return redirect("applications:candidate_application_list")

        previous_attempts = list(
            Application.objects.filter(
                candidate=candidate,
                job=job.internal_detail,
            ).order_by("attempt_number")
        )
        max_allowed = int(getattr(settings, "MAX_APPLICATION_ATTEMPTS_PER_JOB", 3))
        max_attempt = previous_attempts[-1].attempt_number if previous_attempts else 0
        if max_attempt >= max_allowed:
            messages.warning(
                request,
                f"You have reached the maximum of {max_allowed} application attempts for this job.",
            )
            return redirect("jobs:job_detail", job_id=job.job_id)

        form = ApplicationCreateForm()
        return render(
            request,
            "applications/apply_form.html",
            {
                "job": job,
                "internal_detail": job.internal_detail,
                "candidate": candidate,
                "form": form,
                "previous_attempts": previous_attempts,
                "next_attempt_number": max_attempt + 1,
            },
        )

    def post(self, request, job_id, *args, **kwargs):
        job, candidate, early_response = self._load_job_and_validate(request, job_id)
        if early_response is not None:
            return early_response

        form = ApplicationCreateForm(request.POST)
        if not form.is_valid():
            previous_attempts = list(
                Application.objects.filter(
                    candidate=candidate,
                    job=job.internal_detail,
                ).order_by("attempt_number")
            )
            max_attempt = previous_attempts[-1].attempt_number if previous_attempts else 0
            return render(
                request,
                "applications/apply_form.html",
                {
                    "job": job,
                    "internal_detail": job.internal_detail,
                    "candidate": candidate,
                    "form": form,
                    "previous_attempts": previous_attempts,
                    "next_attempt_number": max_attempt + 1,
                },
            )

        max_allowed = int(getattr(settings, "MAX_APPLICATION_ATTEMPTS_PER_JOB", 3))
        with transaction.atomic():
            locked_internal = InternalJob.objects.select_for_update().select_related("job").get(
                pk=job.internal_detail.job_id
            )
            if not _is_internal_job_open(locked_internal.job):
                messages.error(request, "This job is no longer accepting applications.")
                return redirect("jobs:job_detail", job_id=job.job_id)

            active_exists = (
                Application.objects.select_for_update()
                .filter(candidate=candidate, job=locked_internal)
                .exclude(application_status=Application.ApplicationStatus.WITHDRAWN)
                .exists()
            )
            if active_exists:
                messages.info(request, "You already have an active application for this job.")
                return redirect("applications:candidate_application_list")

            max_attempt = (
                Application.objects.filter(candidate=candidate, job=locked_internal).aggregate(
                    max_num=Max("attempt_number")
                )["max_num"]
                or 0
            )
            if max_attempt >= max_allowed:
                messages.warning(
                    request,
                    f"You have reached the maximum of {max_allowed} application attempts for this job.",
                )
                return redirect("jobs:job_detail", job_id=job.job_id)

            new_attempt = max_attempt + 1
            Application.objects.create(
                candidate=candidate,
                job=locked_internal,
                attempt_number=new_attempt,
                application_status=Application.ApplicationStatus.APPLIED,
                cover_letter=form.cleaned_data.get("cover_letter"),
            )

        messages.success(
            request,
            f"Application attempt #{new_attempt} submitted for '{job.title}'.",
        )
        return redirect("applications:candidate_application_list")


class WithdrawApplicationView(RoleRequiredMixin, View):
    """POST-only candidate withdrawal keeping historical application rows intact."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    http_method_names = ["post"]

    def post(self, request, application_id, *args, **kwargs):
        candidate = _get_or_create_candidate(request.user)
        application = get_object_or_404(
            Application.objects.select_related("job__job", "candidate"),
            pk=application_id,
        )
        if application.candidate_id != candidate.candidate_id:
            raise PermissionDenied("You can only withdraw your own job applications.")

        default_next = reverse("applications:candidate_application_list")
        next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or default_next
        if not url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            next_url = default_next

        with transaction.atomic():
            locked_app = Application.objects.select_for_update().get(pk=application.application_id)
            if locked_app.application_status not in Application.WITHDRAWABLE_STATUSES:
                messages.warning(
                    request,
                    f"Cannot withdraw an application currently marked {locked_app.get_application_status_display()}.",
                )
                return redirect(next_url)
            locked_app.application_status = Application.ApplicationStatus.WITHDRAWN
            locked_app.save(update_fields=["application_status"])

        messages.info(
            request,
            f"Withdrew application attempt #{locked_app.attempt_number} for '{application.job.job.title}'.",
        )
        return redirect(next_url)


class ExternalApplyRedirectView(View):
    """Redirect cleanly to an active external job's validated `original_url`."""

    def get(self, request, job_id, *args, **kwargs):
        job = get_object_or_404(
            Job.objects.select_related("external_detail"),
            pk=job_id,
        )
        if (
            job.origin_type != Job.OriginType.EXTERNAL
            or not hasattr(job, "external_detail")
            or job.status != Job.Status.ACTIVE
        ):
            raise Http404("Active external job posting not found.")

        try:
            target_url = validate_external_url(job.external_detail.original_url)
        except ValueError as exc:
            raise Http404("Invalid external application URL.") from exc
        return redirect(target_url)


class CandidateApplicationListView(RoleRequiredMixin, ListView):
    """Display all internal job applications submitted by the logged-in candidate."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    model = Application
    template_name = "applications/candidate_application_list.html"
    context_object_name = "applications"
    paginate_by = 12

    def get_queryset(self):
        candidate = _get_or_create_candidate(self.request.user)
        qs = (
            Application.objects.filter(candidate=candidate)
            .select_related("job__job", "job__company")
            .order_by("-applied_at", "-application_id")
        )
        status_filter = (self.request.GET.get("status") or "").strip().upper()
        if status_filter in Application.ApplicationStatus.values:
            qs = qs.filter(application_status=status_filter)
        self.status_filter = status_filter or "ALL"
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_filter"] = getattr(self, "status_filter", "ALL")
        context["status_choices"] = Application.ApplicationStatus.choices
        return context


class RecruiterJobApplicantsView(VerifiedRecruiterMixin, ListView):
    """Allow verified recruiters of a job's company to review all applicants."""

    model = Application
    template_name = "applications/recruiter_job_applicants.html"
    context_object_name = "applications"
    paginate_by = 15

    def dispatch(self, request, *args, **kwargs):
        self.internal_job = get_object_or_404(
            InternalJob.objects.select_related("job", "company", "posted_by"),
            pk=kwargs["job_id"],
        )
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        if not super().test_func():
            return False
        recruiter = getattr(self.request.user, "recruiter_profile", None)
        verified_company = get_verified_company(recruiter) if recruiter is not None else None
        return (
            verified_company is not None
            and verified_company.company_id == self.internal_job.company_id
        )

    def get_queryset(self):
        qs = (
            Application.objects.filter(job=self.internal_job)
            .select_related("candidate__user")
            .order_by("-applied_at", "-application_id")
        )
        status_filter = (self.request.GET.get("status") or "").strip().upper()
        if status_filter in Application.ApplicationStatus.values:
            qs = qs.filter(application_status=status_filter)
        self.status_filter = status_filter or "ALL"
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "internal_job": self.internal_job,
                "job": self.internal_job.job,
                "status_filter": getattr(self, "status_filter", "ALL"),
                "status_choices": Application.ApplicationStatus.choices,
                "recruiter_status_choices": ApplicationStatusUpdateForm.RECRUITER_ALLOWED_STATUSES,
            }
        )
        return context


class RecruiterApplicationStatusUpdateView(VerifiedRecruiterMixin, View):
    """POST-only status transition endpoint for verified company recruiters."""

    http_method_names = ["post"]

    def post(self, request, application_id, *args, **kwargs):
        application = get_object_or_404(
            Application.objects.select_related("job__company", "job__job", "candidate"),
            pk=application_id,
        )
        _require_company_recruiter(request.user, application.job)
        redirect_url = reverse(
            "applications:recruiter_job_applicants",
            kwargs={"job_id": application.job_id},
        )

        if application.application_status == Application.ApplicationStatus.WITHDRAWN:
            messages.warning(request, "Withdrawn applications cannot be modified.")
            return redirect(redirect_url)

        form = ApplicationStatusUpdateForm(request.POST)
        if not form.is_valid():
            messages.error(request, "Invalid application status selected.")
            return redirect(redirect_url)

        new_status = form.cleaned_data["application_status"]
        with transaction.atomic():
            locked_app = Application.objects.select_for_update().get(pk=application.application_id)
            if locked_app.application_status == Application.ApplicationStatus.WITHDRAWN:
                messages.warning(request, "Withdrawn applications cannot be modified.")
                return redirect(redirect_url)
            old_status = locked_app.application_status
            if old_status == new_status:
                messages.info(request, f"Application status is already {new_status}.")
                return redirect(redirect_url)
            locked_app.application_status = new_status
            locked_app.save(update_fields=["application_status"])

        messages.success(
            request,
            f"Updated {application.candidate.full_name}'s status from {old_status} to {new_status}.",
        )
        return redirect(redirect_url)


class RecruiterApplicantResumeDownloadView(VerifiedRecruiterMixin, View):
    """Allow verified company recruiters to access resumes of their company's applicants."""

    def get(self, request, application_id, *args, **kwargs):
        application = get_object_or_404(
            Application.objects.select_related("job__company", "candidate"),
            pk=application_id,
        )
        _require_company_recruiter(request.user, application.job)
        candidate = application.candidate
        resume_path = (candidate.resume_url or "").strip()

        if candidate.is_external_resume:
            return redirect(validate_external_url(resume_path))

        if not _is_safe_local_resume_path(resume_path) or not default_storage.exists(resume_path):
            raise Http404("No uploaded resume file found for this applicant.")

        _, ext = os.path.splitext(resume_path)
        download_name = f"applicant_resume_{candidate.candidate_id}{ext.lower()}"
        file_handle = default_storage.open(resume_path, "rb")
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=download_name,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response
