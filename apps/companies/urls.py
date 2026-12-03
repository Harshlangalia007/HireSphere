"""URL routing for the companies application."""

from django.urls import path

from apps.companies.views import (
    CompanyCreateView,
    CompanyDetailView,
    CompanyListView,
    CompanyToggleStatusView,
    CompanyUpdateView,
)

app_name = "companies"

urlpatterns = [
    path("", CompanyListView.as_view(), name="company_list"),
    path("create/", CompanyCreateView.as_view(), name="company_create"),
    path("<int:company_id>/", CompanyDetailView.as_view(), name="company_detail"),
    path("<int:company_id>/edit/", CompanyUpdateView.as_view(), name="company_edit"),
    path(
        "<int:company_id>/toggle-status/",
        CompanyToggleStatusView.as_view(),
        name="company_toggle_status",
    ),
]
