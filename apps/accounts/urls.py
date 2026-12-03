"""URL configuration for the accounts application."""

from django.urls import path

from apps.accounts.views import (
    CandidateRegistrationView,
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
