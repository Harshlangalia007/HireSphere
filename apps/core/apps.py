"""AppConfig for the HireSphere core application."""

from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Configuration for shared base templates, static assets, and landing view."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    verbose_name = "Core"
