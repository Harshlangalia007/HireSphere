"""Authentication and candidate registration views for HireSphere."""

import os
import posixpath
import secrets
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
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils import timezone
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
from apps.accounts.linkedin import (
    LinkedInOAuthError,
    build_linkedin_authorization_url,
    exchange_code_for_token,
    fetch_linkedin_userinfo,
    get_linkedin_redirect_uri,
    is_linkedin_configured,
)
from apps.accounts.models import Candidate, Recruiter, User
from apps.accounts.permissions import RoleRequiredMixin
from apps.accounts.verification import (
    can_post_internal_jobs,
    check_email_domain_match,
    recalculate_recruiter_approval_status,
)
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
                "linkedin_configured": is_linkedin_configured(),
                "can_post_jobs": can_post_internal_jobs(self.request.user),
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


class LinkedInConnectView(RoleRequiredMixin, View):
    """Initiate (or reconnect) LinkedIn OIDC 3-legged OAuth flow for a recruiter."""

    allowed_roles = (User.AccountRole.RECRUITER,)
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        if not is_linkedin_configured():
            messages.warning(
                request,
                "LinkedIn OAuth credentials are not configured in .env yet.",
            )
            return redirect("accounts:recruiter_dashboard")

        state = secrets.token_urlsafe(32)
        request.session["linkedin_oauth_state"] = state
        redirect_uri = get_linkedin_redirect_uri(
            request, reverse("accounts:linkedin_callback")
        )
        return redirect(build_linkedin_authorization_url(redirect_uri, state))


class LinkedInCallbackView(RoleRequiredMixin, View):
    """Handle LinkedIn OIDC callback and record verified LinkedIn member identity."""

    allowed_roles = (User.AccountRole.RECRUITER,)
    http_method_names = ["get"]

    def _fail(self, request, recruiter, message_text):
        recruiter.linkedin_status = Recruiter.LinkedInStatus.FAILED
        recruiter.save(update_fields=["linkedin_status"])
        messages.error(request, message_text)
        return redirect("accounts:recruiter_dashboard")

    def get(self, request, *args, **kwargs):
        recruiter = get_or_create_recruiter_profile(request.user)

        expected_state = request.session.pop("linkedin_oauth_state", None)
        received_state = (request.GET.get("state") or "").strip()
        if (
            not expected_state
            or not received_state
            or not secrets.compare_digest(expected_state, received_state)
        ):
            return self._fail(
                request,
                recruiter,
                "LinkedIn authorization state validation failed. Please try connecting again.",
            )

        if request.GET.get("error"):
            return self._fail(
                request,
                recruiter,
                "LinkedIn authorization was cancelled or denied.",
            )

        code = (request.GET.get("code") or "").strip()
        if not code:
            return self._fail(
                request,
                recruiter,
                "Missing LinkedIn authorization code. Please try connecting again.",
            )

        if not is_linkedin_configured():
            return self._fail(
                request,
                recruiter,
                "LinkedIn OAuth credentials are not configured.",
            )

        redirect_uri = get_linkedin_redirect_uri(
            request, reverse("accounts:linkedin_callback")
        )
        try:
            access_token = exchange_code_for_token(code, redirect_uri)
            userinfo = fetch_linkedin_userinfo(access_token)
        except LinkedInOAuthError as exc:
            return self._fail(request, recruiter, str(exc))

        member_id = userinfo["sub"]
        if Recruiter.objects.filter(linkedin_member_id=member_id).exclude(pk=recruiter.pk).exists():
            return self._fail(
                request,
                recruiter,
                "This LinkedIn account is already linked to another recruiter profile.",
            )

        try:
            with transaction.atomic():
                recruiter.linkedin_member_id = member_id
                recruiter.linkedin_status = Recruiter.LinkedInStatus.CONNECTED
                recruiter.linkedin_connected_at = timezone.now()
                recruiter.save(
                    update_fields=[
                        "linkedin_member_id",
                        "linkedin_status",
                        "linkedin_connected_at",
                    ]
                )
        except IntegrityError:
            return self._fail(
                request,
                recruiter,
                "This LinkedIn account is already linked to another recruiter profile.",
            )

        messages.success(
            request,
            "LinkedIn account connected successfully. Your employment claim is ready for admin review.",
        )
        return redirect("accounts:recruiter_dashboard")


class AdminRecruiterVerificationListView(RoleRequiredMixin, TemplateView):
    """Admin review queue for recruiter LinkedIn identity and employment claims."""

    allowed_roles = (User.AccountRole.ADMIN,)
    template_name = "accounts/admin_recruiter_verification.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        status_filter = (self.request.GET.get("status") or "PENDING").strip().upper()
        valid_filters = ("PENDING", "VERIFIED", "REJECTED", "ALL")
        if status_filter not in valid_filters:
            status_filter = "PENDING"

        base_qs = RecruiterEmployment.objects.select_related(
            "recruiter__user",
            "company",
        ).order_by("verification_status", "company__company_name", "recruiter__user__email")

        employments_qs = (
            base_qs
            if status_filter == "ALL"
            else base_qs.filter(verification_status=status_filter)
        )

        rows = []
        for emp in employments_qs:
            rows.append(
                {
                    "employment": emp,
                    "domain_match": check_email_domain_match(
                        emp.recruiter.user.email,
                        emp.company.website,
                    ),
                }
            )

        context.update(
            {
                "status_filter": status_filter,
                "rows": rows,
                "pending_count": base_qs.filter(
                    verification_status=RecruiterEmployment.VerificationStatus.PENDING
                ).count(),
                "verified_count": base_qs.filter(
                    verification_status=RecruiterEmployment.VerificationStatus.VERIFIED
                ).count(),
                "rejected_count": base_qs.filter(
                    verification_status=RecruiterEmployment.VerificationStatus.REJECTED
                ).count(),
                "all_count": base_qs.count(),
            }
        )
        return context


class AdminEmploymentReviewView(RoleRequiredMixin, View):
    """POST-only admin endpoint to approve or reject a recruiter employment claim."""

    allowed_roles = (User.AccountRole.ADMIN,)
    http_method_names = ["post"]

    def post(self, request, employment_id, *args, **kwargs):
        action = (request.POST.get("action") or "").strip().lower()
        next_status = (request.POST.get("next_status") or "PENDING").strip().upper()
        if next_status not in ("PENDING", "VERIFIED", "REJECTED", "ALL"):
            next_status = "PENDING"

        redirect_url = f"{reverse('accounts:admin_recruiter_verification')}?status={next_status}"

        with transaction.atomic():
            employment = get_object_or_404(
                RecruiterEmployment.objects.select_for_update().select_related(
                    "recruiter__user", "company"
                ),
                pk=employment_id,
            )
            now = timezone.now()

            if action == "approve":
                if employment.recruiter.linkedin_status != Recruiter.LinkedInStatus.CONNECTED:
                    messages.error(
                        request,
                        f"Cannot approve {employment.recruiter.user.email} until LinkedIn is connected.",
                    )
                    return redirect(redirect_url)

                employment.verification_status = RecruiterEmployment.VerificationStatus.VERIFIED
                employment.checked_at = now
                employment.verified_at = now
                employment.save(
                    update_fields=["verification_status", "checked_at", "verified_at"]
                )
                # Enforce single active verified company per recruiter
                RecruiterEmployment.objects.filter(
                    recruiter=employment.recruiter,
                    verification_status=RecruiterEmployment.VerificationStatus.VERIFIED,
                ).exclude(pk=employment.pk).delete()
                recalculate_recruiter_approval_status(employment.recruiter)
                messages.success(
                    request,
                    f"Approved {employment.recruiter.user.email} for {employment.company.company_name}.",
                )
            elif action == "reject":
                employment.verification_status = RecruiterEmployment.VerificationStatus.REJECTED
                employment.checked_at = now
                employment.verified_at = None
                employment.save(
                    update_fields=["verification_status", "checked_at", "verified_at"]
                )
                recalculate_recruiter_approval_status(employment.recruiter)
                messages.info(
                    request,
                    f"Rejected {employment.recruiter.user.email} for {employment.company.company_name}.",
                )
            else:
                messages.error(request, "Invalid verification action.")

        return redirect(redirect_url)
