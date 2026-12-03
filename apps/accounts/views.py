"""Authentication and candidate registration views for HireSphere."""

import os
import posixpath
import uuid

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeDoneView,
    PasswordChangeView,
)
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import FormView, TemplateView, UpdateView

from apps.accounts.forms import (
    CandidateProfileForm,
    CandidateRegistrationForm,
    EmailAuthenticationForm,
    RecruiterEmploymentForm,
    RecruiterRegistrationForm,
    StyledPasswordChangeForm,
)
from apps.accounts.models import Candidate, Recruiter, User
from apps.accounts.permissions import RoleRequiredMixin
from apps.companies.models import Company, RecruiterEmployment


def get_or_create_candidate_profile(user):
    """Fetch the 1:1 Candidate row for a CANDIDATE user, creating a fallback if missing."""
    candidate, _ = Candidate.objects.get_or_create(
        user=user,
        defaults={"full_name": user.email.split("@")[0][:150]},
    )
    return candidate


def get_or_create_recruiter_profile(user):
    """Fetch the 1:1 Recruiter row for a RECRUITER user, creating a fallback if missing."""
    recruiter, _ = Recruiter.objects.get_or_create(user=user)
    return recruiter


def _resolve_or_create_company(cleaned_data):
    """Return the selected existing Company or create a new ACTIVE Company."""
    existing = cleaned_data.get("existing_company")
    if existing is not None:
        return existing
    return Company.objects.create(
        company_name=cleaned_data["company_name"],
        industry=cleaned_data.get("industry"),
        location=cleaned_data.get("location"),
        website=cleaned_data.get("website"),
        company_status=Company.CompanyStatus.ACTIVE,
    )


def _is_safe_local_resume_path(path):
    """Ensure stored local resume paths stay strictly inside `resumes/` without traversal."""
    if not path or not path.startswith("resumes/"):
        return False
    normalized = posixpath.normpath(path)
    return normalized.startswith("resumes/") and ".." not in normalized.split("/")


def _delete_local_resume_if_exists(path):
    """Delete an orphaned local resume file from storage if it exists."""
    if _is_safe_local_resume_path(path) and default_storage.exists(path):
        default_storage.delete(path)


class CandidateRegistrationView(FormView):
    """Register a new candidate user and linked candidate profile atomically."""

    template_name = "accounts/register_candidate.html"
    form_class = CandidateRegistrationForm
    success_url = reverse_lazy("core:home")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        full_name = form.cleaned_data["full_name"]
        password = form.cleaned_data["password1"]

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    email=email,
                    password=password,
                    account_role=User.AccountRole.CANDIDATE,
                    account_status=User.AccountStatus.ACTIVE,
                )
                Candidate.objects.create(user=user, full_name=full_name)
        except IntegrityError:
            form.add_error("email", "An account with this email address already exists.")
            return self.form_invalid(form)

        login(self.request, user)
        messages.success(
            self.request,
            f"Welcome to HireSphere, {full_name}! Your candidate account is active.",
        )
        return super().form_valid(form)


class UserLoginView(LoginView):
    """Email-based login view enforcing account_status checks."""

    template_name = "accounts/login.html"
    authentication_form = EmailAuthenticationForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Signed in as {self.request.user.email}.")
        return response


class UserLogoutView(LogoutView):
    """POST-only logout view clearing the user session."""

    next_page = reverse_lazy("core:home")

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been signed out.")
        return response


class UserPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    """Allow authenticated users to change their password."""

    template_name = "accounts/password_change.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("accounts:password_change_done")


class UserPasswordChangeDoneView(LoginRequiredMixin, PasswordChangeDoneView):
    """Confirmation page after a successful password change."""

    template_name = "accounts/password_change_done.html"


class CandidateProfileDetailView(RoleRequiredMixin, TemplateView):
    """Display the logged-in candidate's profile and resume status."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    template_name = "accounts/candidate_profile.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        candidate = get_or_create_candidate_profile(self.request.user)
        completed, total, percentage = candidate.completeness_stats
        context.update(
            {
                "candidate": candidate,
                "completed_fields": completed,
                "total_fields": total,
                "completeness_percentage": percentage,
            }
        )
        return context


class CandidateProfileUpdateView(RoleRequiredMixin, UpdateView):
    """Allow the logged-in candidate to edit profile details and resume."""

    allowed_roles = (User.AccountRole.CANDIDATE,)
    form_class = CandidateProfileForm
    template_name = "accounts/candidate_profile_edit.html"
    success_url = reverse_lazy("accounts:candidate_profile")

    def get_object(self, queryset=None):
        return get_or_create_candidate_profile(self.request.user)

    def form_valid(self, form):
        candidate = form.save(commit=False)
        old_resume = candidate.resume_url
        uploaded_file = form.cleaned_data.get("resume_file")
        external_url = form.cleaned_data.get("resume_url")
        remove_resume = form.cleaned_data.get("remove_resume")

        new_saved_path = None
        old_file_to_delete = None

        if remove_resume:
            candidate.resume_url = None
            if _is_safe_local_resume_path(old_resume):
                old_file_to_delete = old_resume
        elif uploaded_file:
            _, ext = os.path.splitext(uploaded_file.name or "")
            storage_name = f"resumes/{self.request.user.user_id}/{uuid.uuid4().hex}{ext.lower()}"
            new_saved_path = default_storage.save(storage_name, uploaded_file)
            candidate.resume_url = new_saved_path
            if _is_safe_local_resume_path(old_resume) and old_resume != new_saved_path:
                old_file_to_delete = old_resume
        elif external_url:
            candidate.resume_url = external_url
            if _is_safe_local_resume_path(old_resume):
                old_file_to_delete = old_resume
        elif candidate.is_external_resume:
            # User cleared a previously saved external URL without uploading a file.
            candidate.resume_url = None

        try:
            with transaction.atomic():
                candidate.save()
                if old_file_to_delete:
                    transaction.on_commit(
                        lambda path=old_file_to_delete: _delete_local_resume_if_exists(path)
                    )
        except Exception:
            if new_saved_path:
                _delete_local_resume_if_exists(new_saved_path)
            raise

        self.object = candidate
        messages.success(self.request, "Your candidate profile has been updated.")
        return redirect(self.get_success_url())


class CandidateResumeDownloadView(RoleRequiredMixin, View):
    """Serve the logged-in candidate's uploaded resume securely."""

    allowed_roles = (User.AccountRole.CANDIDATE,)

    def get(self, request, *args, **kwargs):
        candidate = get_or_create_candidate_profile(request.user)
        resume_path = (candidate.resume_url or "").strip()

        if not _is_safe_local_resume_path(resume_path) or not default_storage.exists(resume_path):
            raise Http404("No uploaded resume file found.")

        _, ext = os.path.splitext(resume_path)
        download_name = f"resume_candidate_{candidate.candidate_id}{ext.lower()}"
        file_handle = default_storage.open(resume_path, "rb")
        response = FileResponse(
            file_handle,
            as_attachment=True,
            filename=download_name,
        )
        response["X-Content-Type-Options"] = "nosniff"
        return response


class RecruiterRegistrationView(FormView):
    """Register a RECRUITER user, recruiter record, company, and employment claim atomically."""

    template_name = "accounts/register_recruiter.html"
    form_class = RecruiterRegistrationForm
    success_url = reverse_lazy("accounts:recruiter_dashboard")

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("core:home")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        password = form.cleaned_data["password1"]

        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    email=email,
                    password=password,
                    account_role=User.AccountRole.RECRUITER,
                    account_status=User.AccountStatus.ACTIVE,
                )
                recruiter = Recruiter.objects.create(
                    user=user,
                    linkedin_status=Recruiter.LinkedInStatus.NOT_CONNECTED,
                    approval_status=Recruiter.ApprovalStatus.PENDING,
                )
                company = _resolve_or_create_company(form.cleaned_data)
                RecruiterEmployment.objects.create(
                    recruiter=recruiter,
                    company=company,
                    employer_name=form.cleaned_data["employer_name"],
                    verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
                    verification_status=RecruiterEmployment.VerificationStatus.PENDING,
                )
        except IntegrityError:
            form.add_error(
                None,
                "Could not complete registration because a duplicate email or employment record already exists.",
            )
            return self.form_invalid(form)

        login(self.request, user)
        messages.success(
            self.request,
            "Recruiter account created. Your verification and approval are currently pending.",
        )
        return super().form_valid(form)


class RecruiterDashboardView(RoleRequiredMixin, TemplateView):
    """Display recruiter approval status, LinkedIn status, and employment claims."""

    allowed_roles = (User.AccountRole.RECRUITER,)
    template_name = "accounts/recruiter_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        recruiter = get_or_create_recruiter_profile(self.request.user)
        employments = recruiter.employments.select_related("company").order_by(
            "company__company_name"
        )
        context.update(
            {
                "recruiter": recruiter,
                "employments": employments,
            }
        )
        return context


class RecruiterEmploymentCreateView(RoleRequiredMixin, FormView):
    """Allow an authenticated recruiter to submit an additional employment claim."""

    allowed_roles = (User.AccountRole.RECRUITER,)
    template_name = "accounts/recruiter_employment_form.html"
    form_class = RecruiterEmploymentForm
    success_url = reverse_lazy("accounts:recruiter_dashboard")

    def get_initial(self):
        initial = super().get_initial()
        company_id = (self.request.GET.get("company") or "").strip()
        if company_id.isdigit():
            company = Company.objects.filter(
                company_id=int(company_id),
                company_status=Company.CompanyStatus.ACTIVE,
            ).first()
            if company is not None:
                initial["existing_company"] = company
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["recruiter"] = get_or_create_recruiter_profile(self.request.user)
        return kwargs

    def form_valid(self, form):
        recruiter = get_or_create_recruiter_profile(self.request.user)
        try:
            with transaction.atomic():
                company = _resolve_or_create_company(form.cleaned_data)
                RecruiterEmployment.objects.create(
                    recruiter=recruiter,
                    company=company,
                    employer_name=form.cleaned_data["employer_name"],
                    verification_method=RecruiterEmployment.VerificationMethod.MANUAL,
                    verification_status=RecruiterEmployment.VerificationStatus.PENDING,
                )
        except IntegrityError:
            form.add_error(
                None,
                "You have already submitted an employment claim for this company.",
            )
            return self.form_invalid(form)

        messages.success(
            self.request,
            "Employment claim submitted for verification.",
        )
        return super().form_valid(form)
