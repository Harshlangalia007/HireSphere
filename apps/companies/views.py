"""Views for company directory, details, creation, editing, and team visibility."""

from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import CreateView, DetailView, ListView, UpdateView

from apps.accounts.models import User
from apps.accounts.permissions import RoleRequiredMixin
from apps.companies.forms import CompanyAdminForm, CompanyForm
from apps.companies.models import Company, RecruiterEmployment
from apps.companies.permissions import CompanyManageMixin, can_manage_company
from apps.jobs.models import InternalJob, Job


class CompanyListView(ListView):
    """Public searchable directory of active companies (all statuses for admins)."""

    model = Company
    template_name = "companies/company_list.html"
    context_object_name = "companies"
    paginate_by = 12

    def get_queryset(self):
        qs = Company.objects.annotate(
            verified_recruiter_count=Count(
                "recruiter_employments",
                filter=Q(
                    recruiter_employments__verification_status=(
                        RecruiterEmployment.VerificationStatus.VERIFIED
                    )
                ),
            )
        )

        is_admin = self.request.user.is_authenticated and self.request.user.is_admin
        status_filter = (self.request.GET.get("status") or "").strip().upper()

        if is_admin:
            if status_filter in (
                Company.CompanyStatus.ACTIVE,
                Company.CompanyStatus.INACTIVE,
            ):
                qs = qs.filter(company_status=status_filter)
        else:
            qs = qs.filter(company_status=Company.CompanyStatus.ACTIVE)

        query = (self.request.GET.get("q") or "").strip()
        if query:
            qs = qs.filter(
                Q(company_name__icontains=query)
                | Q(industry__icontains=query)
                | Q(location__icontains=query)
            )

        return qs.order_by("company_name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["search_query"] = (self.request.GET.get("q") or "").strip()
        context["status_filter"] = (self.request.GET.get("status") or "").strip().upper()
        return context


class CompanyDetailView(DetailView):
    """Display company profile, verified recruiter count, and authorized team list."""

    model = Company
    pk_url_kwarg = "company_id"
    template_name = "companies/company_detail.html"
    context_object_name = "company"

    def get_object(self, queryset=None):
        company = super().get_object(queryset=queryset)
        is_admin = self.request.user.is_authenticated and self.request.user.is_admin
        if company.company_status != Company.CompanyStatus.ACTIVE and not is_admin:
            raise Http404("Company not found.")
        return company

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        company = self.object
        user = self.request.user

        verified_recruiter_count = company.recruiter_employments.filter(
            verification_status=RecruiterEmployment.VerificationStatus.VERIFIED
        ).count()

        can_manage = can_manage_company(user, company)

        team_employments = None
        if can_manage:
            # Recruiter emails and employment statuses are only exposed to ADMIN
            # and VERIFIED recruiters of this company.
            team_employments = company.recruiter_employments.select_related(
                "recruiter__user"
            ).order_by("verification_status", "recruiter__user__email")

        my_employment = None
        if user.is_authenticated and user.is_recruiter:
            my_employment = RecruiterEmployment.objects.filter(
                recruiter__user=user,
                company=company,
            ).first()

        open_internal_jobs = (
            InternalJob.objects.filter(
                company=company,
                job__status=Job.Status.ACTIVE,
            )
            .select_related("job")
            .order_by("-job__posted_at", "-job__created_at")
        )

        context.update(
            {
                "verified_recruiter_count": verified_recruiter_count,
                "can_manage": can_manage,
                "team_employments": team_employments,
                "my_employment": my_employment,
                "open_internal_jobs": open_internal_jobs,
            }
        )
        return context


class CompanyCreateView(RoleRequiredMixin, CreateView):
    """Allow ADMIN users to create a new company profile."""

    allowed_roles = (User.AccountRole.ADMIN,)
    model = Company
    form_class = CompanyAdminForm
    template_name = "companies/company_form.html"

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Company '{self.object.company_name}' has been created.",
        )
        return response

    def get_success_url(self):
        return reverse("companies:company_detail", kwargs={"company_id": self.object.company_id})


class CompanyUpdateView(CompanyManageMixin, UpdateView):
    """Allow ADMIN or VERIFIED recruiters of an active company to edit its profile."""

    model = Company
    pk_url_kwarg = "company_id"
    template_name = "companies/company_form.html"

    def get_form_class(self):
        if self.request.user.is_admin:
            return CompanyAdminForm
        return CompanyForm

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(
            self.request,
            f"Company '{self.object.company_name}' has been updated.",
        )
        return response

    def get_success_url(self):
        return reverse("companies:company_detail", kwargs={"company_id": self.object.company_id})


class CompanyToggleStatusView(RoleRequiredMixin, View):
    """POST-only ADMIN endpoint to toggle company ACTIVE/INACTIVE without deletion."""

    allowed_roles = (User.AccountRole.ADMIN,)
    http_method_names = ["post"]

    def post(self, request, company_id, *args, **kwargs):
        company = get_object_or_404(Company, pk=company_id)
        with transaction.atomic():
            if company.company_status == Company.CompanyStatus.ACTIVE:
                company.company_status = Company.CompanyStatus.INACTIVE
            else:
                company.company_status = Company.CompanyStatus.ACTIVE
            company.save(update_fields=["company_status"])

        messages.success(
            request,
            f"Company '{company.company_name}' is now {company.company_status}.",
        )
        return redirect("companies:company_detail", company_id=company.company_id)
