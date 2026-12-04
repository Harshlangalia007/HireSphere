"""AppConfig for `apps.applications`."""

from django.apps import AppConfig


class ApplicationsConfig(AppConfig):
    """Configuration for internal job applications and tracking."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.applications"
    verbose_name = "Job Applications"
