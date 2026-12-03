"""URL configuration for the accounts application."""

from django.urls import path

from apps.accounts.views import (
    AdminEmploymentReviewView,
    AdminRecruiterVerificationListView,
    CandidateProfileDetailView,
    CandidateProfileUpdateView,
    CandidateRegistrationView,
    CandidateResumeDownloadView,
    LinkedInCallbackView,
    LinkedInConnectView,
    RecruiterDashboardView,
    RecruiterEmploymentCreateView,
    RecruiterRegistrationView,
    UserLoginView,
    UserLogoutView,
    UserPasswordChangeDoneView,
    UserPasswordChangeView,
)

app_name = "accounts"

urlpatterns = [
    path("login/", UserLoginView.as_view(), name="login"),
    path("logout/", UserLogoutView.as_view(), name="logout"),
    path(
        "register/candidate/",
        CandidateRegistrationView.as_view(),
        name="register_candidate",
    ),
    path(
        "register/recruiter/",
        RecruiterRegistrationView.as_view(),
        name="register_recruiter",
    ),
    path(
        "candidate/profile/",
        CandidateProfileDetailView.as_view(),
        name="candidate_profile",
    ),
    path(
        "candidate/profile/edit/",
        CandidateProfileUpdateView.as_view(),
        name="candidate_profile_edit",
    ),
    path(
        "candidate/resume/",
        CandidateResumeDownloadView.as_view(),
        name="candidate_resume_download",
    ),
    path(
        "recruiter/dashboard/",
        RecruiterDashboardView.as_view(),
        name="recruiter_dashboard",
    ),
    path(
        "recruiter/employment/submit/",
        RecruiterEmploymentCreateView.as_view(),
        name="recruiter_employment_submit",
    ),
    path(
        "recruiter/linkedin/connect/",
        LinkedInConnectView.as_view(),
        name="linkedin_connect",
    ),
    path(
        "recruiter/linkedin/callback/",
        LinkedInCallbackView.as_view(),
        name="linkedin_callback",
    ),
    path(
        "admin/recruiters/",
        AdminRecruiterVerificationListView.as_view(),
        name="admin_recruiter_verification",
    ),
    path(
        "admin/recruiters/employments/<int:employment_id>/review/",
        AdminEmploymentReviewView.as_view(),
        name="admin_employment_review",
    ),
    path(
        "password-change/",
        UserPasswordChangeView.as_view(),
        name="password_change",
    ),
    path(
        "password-change/done/",
        UserPasswordChangeDoneView.as_view(),
        name="password_change_done",
    ),
]
