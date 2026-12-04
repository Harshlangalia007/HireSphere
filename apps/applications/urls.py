"""URL routing for `apps.applications`."""

from django.urls import path

from apps.applications.views import (
    ApplyInternalJobView,
    CandidateApplicationListView,
    ExternalApplyRedirectView,
    RecruiterApplicantResumeDownloadView,
    RecruiterApplicationStatusUpdateView,
    RecruiterJobApplicantsView,
    WithdrawApplicationView,
)

app_name = "applications"

urlpatterns = [
    path("apply/<int:job_id>/", ApplyInternalJobView.as_view(), name="apply_internal"),
    path(
        "<int:application_id>/withdraw/",
        WithdrawApplicationView.as_view(),
        name="withdraw_application",
    ),
    path(
        "external/<int:job_id>/redirect/",
        ExternalApplyRedirectView.as_view(),
        name="external_apply_redirect",
    ),
    path("my/", CandidateApplicationListView.as_view(), name="candidate_application_list"),
    path(
        "recruiter/job/<int:job_id>/",
        RecruiterJobApplicantsView.as_view(),
        name="recruiter_job_applicants",
    ),
    path(
        "recruiter/<int:application_id>/status/",
        RecruiterApplicationStatusUpdateView.as_view(),
        name="recruiter_update_status",
    ),
    path(
        "recruiter/<int:application_id>/resume/",
        RecruiterApplicantResumeDownloadView.as_view(),
        name="recruiter_applicant_resume",
    ),
]
