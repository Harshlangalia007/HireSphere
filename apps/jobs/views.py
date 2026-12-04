"""Views for internal job management, status lifecycle, and job details."""

from datetime import datetime, time

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Max, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import DetailView, FormView, ListView

from apps.accounts.models import Candidate, Recruiter, User
from apps.accounts.permissions import RoleRequiredMixin
from apps.accounts.verification import get_verified_company
from apps.applications.models import Application
from apps.jobs.forms import InternalJobForm, JobFilterForm, JobStatusUpdateForm
from apps.jobs.models import InternalJob, Job, JobStatusHistory, SavedJob
from apps.jobs.permissions import InternalJobOwnerMixin, VerifiedRecruiterMixin
from apps.jobs.services.classification import classify_job


def _get_or_create_candidate_profile(user):
    candidate, _ = Candidate.objects.get_or_create(
        user=user,
        defaults={"full_name": user.email.split("@")[0][:150]},
    )
    return candidate


def closing_date_to_expires_at(closing_date):
    """Convert an optional closing date to 23:59:59 local aware datetime."""
    if closing_date is None:
        return None
    naive_dt = datetime.combine(closing_date, time(23, 59, 59))
    return timezone.make_aware(naive_dt, timezone.get_current_timezone())


class JobDetailView(DetailView):
    """Display job details (public for ACTIVE jobs; visible to owner/ADMIN otherwise)."""

    model = Job
    pk_url_kwarg = "job_id"
    template_name = "jobs/job_detail.html"
    context_object_name = "job"

    def get_queryset(self):
        return Job.objects.select_related(
            "internal_detail__company",
            "internal_detail__posted_by__user",
            "external_detail__source",
        )

    def get_object(self, queryset=None):
        job = super().get_object(queryset=queryset)
        user = self.request.user
        is_admin = user.is_authenticated and user.is_admin
        is_owner = (
            user.is_authenticated
            and user.is_recruiter
            and job.origin_type == Job.OriginType.INTERNAL
            and hasattr(job, "internal_detail")
            and job.internal_detail.posted_by.user_id == user.user_id
        )
        is_viewable_expired_external = (
            job.origin_type == Job.OriginType.EXTERNAL
            and job.status == Job.Status.EXPIRED
        )

        if job.status != Job.Status.ACTIVE and not (
            is_admin or is_owner or is_viewable_expired_external
        ):
            raise Http404("Job not found.")

        self.is_owner = is_owner
        self.is_admin = is_admin
        return job

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        job = self.object
        can_view_history = bool(getattr(self, "is_owner", False) or getattr(self, "is_admin", False))
        can_manage_job = False
        if getattr(self, "is_owner", False) and hasattr(job, "internal_detail"):
            verified_company = get_verified_company(job.internal_detail.posted_by)
            can_manage_job = (
                verified_company is not None
                and verified_company.company_id == job.internal_detail.company_id
            )

        is_saved = False
        candidate_application = None
        candidate_attempts_count = 0
        next_attempt_number = 1
        candidate_attempt_limit_reached = False
        can_review_applicants = False
        user = self.request.user
        if user.is_authenticated and user.is_candidate:
            candidate = _get_or_create_candidate_profile(user)
            is_saved = SavedJob.objects.filter(candidate=candidate, job=job).exists()
            if hasattr(job, "internal_detail"):
                attempts = list(
                    Application.objects.filter(candidate=candidate, job=job.internal_detail)
                    .order_by("-attempt_number")
                )
                candidate_application = next(
                    (
                        attempt
                        for attempt in attempts
                        if attempt.application_status != Application.ApplicationStatus.WITHDRAWN
                    ),
                    None,
                )
                max_attempt = attempts[0].attempt_number if attempts else 0
                max_allowed = int(getattr(settings, "MAX_APPLICATION_ATTEMPTS_PER_JOB", 3))
                candidate_attempts_count = max_attempt
                next_attempt_number = max_attempt + 1
                candidate_attempt_limit_reached = (
                    candidate_application is None and max_attempt >= max_allowed
                )
        elif user.is_authenticated and user.is_recruiter and hasattr(job, "internal_detail"):
            recruiter = getattr(user, "recruiter_profile", None)
            rec_company = get_verified_company(recruiter) if recruiter is not None else None
            can_review_applicants = (
                rec_company is not None
                and rec_company.company_id == job.internal_detail.company_id
            )

        context.update(
            {
                "internal_detail": getattr(job, "internal_detail", None),
                "external_detail": getattr(job, "external_detail", None),
                "job_categories": job.job_categories.select_related("category").order_by(
                    "-match_score", "category__category_name"
                ),
                "is_saved": is_saved,
                "candidate_application": candidate_application,
                "candidate_attempts_count": candidate_attempts_count,
                "next_attempt_number": next_attempt_number,
                "candidate_attempt_limit_reached": candidate_attempt_limit_reached,
                "can_view_history": can_view_history,
                "can_manage_job": can_manage_job,
                "can_review_applicants": can_review_applicants,
                "status_history": job.status_history.all() if can_view_history else None,
            }
        )
        return context


class RecruiterJobListView(VerifiedRecruiterMixin, ListView):
    """List internal jobs posted by the logged-in verified recruiter."""

    model = InternalJob
    template_name = "jobs/recruiter_job_list.html"
    context_object_name = "internal_jobs"
    paginate_by = 15

    def get_queryset(self):
        recruiter = get_object_or_404(Recruiter, user=self.request.user)
        self.recruiter = recruiter
        self.verified_company = get_verified_company(recruiter)

        qs = (
            InternalJob.objects.filter(posted_by=recruiter)
            .select_related("job", "company")
            .annotate(application_count=Count("applications"))
        )
        status_filter = (self.request.GET.get("status") or "ALL").strip().upper()
        if status_filter in Job.Status.values:
            qs = qs.filter(job__status=status_filter)
        self.status_filter = status_filter
        return qs.order_by("-job__created_at")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "verified_company": self.verified_company,
                "status_filter": self.status_filter,
            }
        )
        return context


class InternalJobCreateView(VerifiedRecruiterMixin, FormView):
    """Create an internal job locked to the recruiter's single verified company."""

    template_name = "jobs/internal_job_form.html"
    form_class = InternalJobForm

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_recruiter:
            self.recruiter = Recruiter.objects.filter(user=request.user).first()
            self.verified_company = (
                get_verified_company(self.recruiter) if self.recruiter else None
            )
        else:
            self.recruiter = None
            self.verified_company = None
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["is_create"] = True
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "is_create": True,
                "locked_company": self.verified_company,
            }
        )
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        closing_date = data.get("closing_date")

        with transaction.atomic():
            job = Job.objects.create(
                title=data["title"],
                description=data["description"],
                location=data.get("location"),
                job_type=data["job_type"],
                experience_level=data["experience_level"],
                origin_type=Job.OriginType.INTERNAL,
                status=Job.Status.ACTIVE,
                posted_at=timezone.now(),
                expires_at=closing_date_to_expires_at(closing_date),
            )
            InternalJob.objects.create(
                job=job,
                company=self.verified_company,
                posted_by=self.recruiter,
                closing_date=closing_date,
                salary_min=data.get("salary_min"),
                salary_max=data.get("salary_max"),
            )
            JobStatusHistory.objects.create(
                job=job,
                old_status=None,
                new_status=Job.Status.ACTIVE,
                change_reason="Initial internal job posting",
            )
            classify_job(job)

        messages.success(
            self.request,
            f"Job '{job.title}' published for {self.verified_company.company_name}.",
        )
        return redirect("jobs:job_detail", job_id=job.job_id)


class InternalJobUpdateView(InternalJobOwnerMixin, FormView):
    """Edit an existing internal job owned by the logged-in verified recruiter."""

    template_name = "jobs/internal_job_form.html"
    form_class = InternalJobForm

    def get_object(self):
        if not hasattr(self, "_job_object"):
            self._job_object = get_object_or_404(
                Job.objects.select_related("internal_detail__company", "internal_detail__posted_by"),
                pk=self.kwargs["job_id"],
            )
        return self._job_object

    def get_initial(self):
        job = self.get_object()
        internal = job.internal_detail
        return {
            "title": job.title,
            "job_type": job.job_type,
            "experience_level": job.experience_level,
            "location": job.location,
            "salary_min": internal.salary_min,
            "salary_max": internal.salary_max,
            "closing_date": internal.closing_date,
            "description": job.description,
        }

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["is_create"] = False
        kwargs["original_closing_date"] = self.get_object().internal_detail.closing_date
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        job = self.get_object()
        context.update(
            {
                "is_create": False,
                "job": job,
                "locked_company": job.internal_detail.company,
            }
        )
        return context

    def form_valid(self, form):
        job = self.get_object()
        internal = job.internal_detail
        data = form.cleaned_data
        closing_date = data.get("closing_date")

        with transaction.atomic():
            job.title = data["title"]
            job.description = data["description"]
            job.location = data.get("location")
            job.job_type = data["job_type"]
            job.experience_level = data["experience_level"]
            job.expires_at = closing_date_to_expires_at(closing_date)
            job.save(
                update_fields=[
                    "title",
                    "description",
                    "location",
                    "job_type",
                    "experience_level",
                    "expires_at",
                    "updated_at",
                ]
            )

            internal.closing_date = closing_date
            internal.salary_min = data.get("salary_min")
            internal.salary_max = data.get("salary_max")
            internal.save(update_fields=["closing_date", "salary_min", "salary_max"])
            classify_job(job)

        messages.success(self.request, f"Updated job '{job.title}'.")
        return redirect("jobs:job_detail", job_id=job.job_id)


class InternalJobStatusUpdateView(InternalJobOwnerMixin, View):
    """POST-only endpoint transitioning job status and recording job_status_history."""

    http_method_names = ["post"]

    def get_object(self):
        if not hasattr(self, "_job_object"):
            self._job_object = get_object_or_404(
                Job.objects.select_related("internal_detail__company", "internal_detail__posted_by"),
                pk=self.kwargs["job_id"],
            )
        return self._job_object

    def post(self, request, job_id, *args, **kwargs):
        job = self.get_object()
        form = JobStatusUpdateForm(request.POST)
        next_url = request.POST.get("next") or reverse(
            "jobs:job_detail", kwargs={"job_id": job.job_id}
        )
        if not next_url.startswith("/"):
            next_url = reverse("jobs:job_detail", kwargs={"job_id": job.job_id})

        if not form.is_valid():
            messages.error(request, "Invalid job status transition requested.")
            return redirect(next_url)

        new_status = form.cleaned_data["new_status"]
        change_reason = form.cleaned_data.get("change_reason")

        if job.status == new_status:
            messages.info(request, f"Job status is already {new_status}.")
            return redirect(next_url)

        if (
            new_status == Job.Status.ACTIVE
            and job.internal_detail.closing_date is not None
            and job.internal_detail.closing_date < timezone.localdate()
        ):
            messages.warning(
                request,
                "Cannot reopen a job whose closing date is in the past. Please update the closing date first.",
            )
            return redirect(next_url)

        with transaction.atomic():
            locked_job = Job.objects.select_for_update().get(pk=job.job_id)
            old_status = locked_job.status
            if old_status == new_status:
                messages.info(request, f"Job status is already {new_status}.")
                return redirect(next_url)

            locked_job.status = new_status
            locked_job.save(update_fields=["status", "updated_at"])
            JobStatusHistory.objects.create(
                job=locked_job,
                old_status=old_status,
                new_status=new_status,
                change_reason=change_reason or f"Status changed to {new_status}",
            )

        messages.success(
            request,
            f"Job status updated from {old_status} to {new_status}.",
        )
        return redirect(next_url)


class JobSearchView(ListView):
    """Unified public search & filtering across active internal and external jobs."""

    model = Job
    template_name = "jobs/job_list.html"
    context_object_name = "jobs"
    paginate_by = 12

    def get_filter_form(self):
        if not hasattr(self, "_filter_form"):
            self._filter_form = JobFilterForm(self.request.GET or None)
        return self._filter_form

    def get_queryset(self):
        form = self.get_filter_form()
        cleaned = form.cleaned_data if form.is_valid() else {}

        qs = Job.objects.select_related(
            "internal_detail__company",
            "external_detail__source",
        ).prefetch_related("job_categories__category")

        if cleaned.get("include_expired"):
            qs = qs.filter(
                Q(status=Job.Status.ACTIVE)
                | Q(origin_type=Job.OriginType.EXTERNAL, status=Job.Status.EXPIRED)
            )
        else:
            qs = qs.filter(status=Job.Status.ACTIVE)

        keyword = cleaned.get("q")
        if keyword:
            qs = qs.filter(
                Q(title__icontains=keyword)
                | Q(description__icontains=keyword)
                | Q(internal_detail__company__company_name__icontains=keyword)
                | Q(external_detail__source_company_name__icontains=keyword)
            )

        location = cleaned.get("location")
        if location:
            qs = qs.filter(location__icontains=location)

        job_type = cleaned.get("job_type")
        if job_type:
            qs = qs.filter(job_type=job_type)

        experience_level = cleaned.get("experience_level")
        if experience_level:
            qs = qs.filter(experience_level=experience_level)

        origin_type = cleaned.get("origin_type")
        if origin_type:
            qs = qs.filter(origin_type=origin_type)

        category = cleaned.get("category")
        sort_by = cleaned.get("sort") or "newest"
        if category:
            qs = qs.filter(job_categories__category=category)
            if sort_by == "relevance":
                return qs.annotate(
                    selected_category_score=Max(
                        "job_categories__match_score",
                        filter=Q(job_categories__category=category),
                    )
                ).order_by("-selected_category_score", "-posted_at", "-job_id")
            return qs.distinct().order_by("-posted_at", "-job_id")

        return qs.order_by("-posted_at", "-job_id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query_params = self.request.GET.copy()
        query_params.pop("page", None)

        saved_job_ids = set()
        user = self.request.user
        if user.is_authenticated and user.is_candidate and context.get("jobs"):
            candidate = _get_or_create_candidate_profile(user)
            visible_ids = [j.job_id for j in context["jobs"]]
            saved_job_ids = set(
                SavedJob.objects.filter(candidate=candidate, job_id__in=visible_ids).values_list(
                    "job_id", flat=True
                )
            )

        context.update(
            {
                "filter_form": self.get_filter_form(),
                "filter_querystring": query_params.urlencode(),
                "saved_job_ids": saved_job_ids,
                "has_active_filters": any(
                    bool(val.strip())
                    for key, val in query_params.items()
                    if key != "sort" or val != "newest"
                ),
            }
        )
        return context


class SavedJobListView(RoleRequiredMixin, ListView):
    """Display saved internal and external bookmarks for the logged-in candidate."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    model = SavedJob
    template_name = "jobs/saved_job_list.html"
    context_object_name = "saved_jobs"
    paginate_by = 12

    def get_queryset(self):
        candidate = _get_or_create_candidate_profile(self.request.user)
        return (
            SavedJob.objects.filter(candidate=candidate)
            .select_related(
                "job__internal_detail__company",
                "job__external_detail__source",
            )
            .prefetch_related("job__job_categories__category")
            .order_by("-saved_at")
        )


class ToggleSaveJobView(RoleRequiredMixin, View):
    """POST-only toggle saving/unsaving a job for the logged-in candidate."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    http_method_names = ["post"]

    def post(self, request, job_id, *args, **kwargs):
        job = get_object_or_404(Job, pk=job_id)
        candidate = _get_or_create_candidate_profile(request.user)

        default_next = reverse("jobs:job_detail", kwargs={"job_id": job.job_id})
        next_url = request.POST.get("next") or request.META.get("HTTP_REFERER") or default_next
        if not url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        ):
            next_url = default_next

        with transaction.atomic():
            existing = SavedJob.objects.filter(candidate=candidate, job=job).first()
            if existing is not None:
                existing.delete()
                messages.info(request, f"Removed '{job.title}' from your saved jobs.")
                return redirect(next_url)

            if job.status != Job.Status.ACTIVE:
                if job.origin_type == Job.OriginType.INTERNAL:
                    raise Http404("Job not found.")
                messages.warning(
                    request,
                    "Expired external jobs cannot be newly bookmarked.",
                )
                return redirect(next_url)

            SavedJob.objects.get_or_create(candidate=candidate, job=job)

        messages.success(request, f"Saved '{job.title}' to your saved jobs.")
        return redirect(next_url)
