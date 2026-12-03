"""Authentication and candidate registration views for HireSphere."""

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordChangeDoneView,
    PasswordChangeView,
)
from django.db import IntegrityError, transaction
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import FormView

from apps.accounts.forms import (
    CandidateRegistrationForm,
    EmailAuthenticationForm,
    StyledPasswordChangeForm,
)
from apps.accounts.models import Candidate, User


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
