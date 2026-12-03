"""AppConfig for the HireSphere accounts application."""

from django.apps import AppConfig


class AccountsConfig(AppConfig):
    """Configuration for custom authentication and RBAC."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    verbose_name = "Accounts"
