"""AppConfig for the HireSphere jobs application."""

from django.apps import AppConfig


class JobsConfig(AppConfig):
    """Configuration for internal/external jobs and lifecycle tracking."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.jobs"
    verbose_name = "Jobs"
