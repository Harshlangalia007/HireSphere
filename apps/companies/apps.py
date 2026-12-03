"""AppConfig for the HireSphere companies application."""

from django.apps import AppConfig


class CompaniesConfig(AppConfig):
    """Configuration for company profiles and recruiter employment associations."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.companies"
    verbose_name = "Companies"
