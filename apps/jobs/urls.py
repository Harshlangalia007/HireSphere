"""URL routing for the jobs application."""

from django.urls import path

from apps.jobs.views import (
    InternalJobCreateView,
    InternalJobStatusUpdateView,
    InternalJobUpdateView,
    JobDetailView,
    JobSearchView,
    RecruiterJobListView,
    SavedJobListView,
    ToggleSaveJobView,
)

app_name = "jobs"

urlpatterns = [
    path("", JobSearchView.as_view(), name="job_list"),
    path("saved/", SavedJobListView.as_view(), name="saved_job_list"),
    path("<int:job_id>/", JobDetailView.as_view(), name="job_detail"),
    path("<int:job_id>/save/", ToggleSaveJobView.as_view(), name="toggle_save_job"),
    path("recruiter/manage/", RecruiterJobListView.as_view(), name="recruiter_job_list"),
    path("recruiter/create/", InternalJobCreateView.as_view(), name="internal_job_create"),
    path(
        "recruiter/<int:job_id>/edit/",
        InternalJobUpdateView.as_view(),
        name="internal_job_edit",
    ),
    path(
        "recruiter/<int:job_id>/status/",
        InternalJobStatusUpdateView.as_view(),
        name="internal_job_status",
    ),
]
