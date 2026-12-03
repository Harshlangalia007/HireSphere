"""Models mapped to existing hiresphere user and candidate tables."""

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import models

from apps.accounts.managers import UserManager


class User(AbstractBaseUser):
    """Custom user model mapped to the existing MariaDB `users` table."""

    class AccountRole(models.TextChoices):
        CANDIDATE = "CANDIDATE", "Candidate"
        RECRUITER = "RECRUITER", "Recruiter"
        ADMIN = "ADMIN", "Admin"

    class AccountStatus(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        PENDING = "PENDING", "Pending"

    user_id = models.BigAutoField(primary_key=True)
    email = models.EmailField(max_length=255, unique=True)
    password = models.CharField(max_length=255, db_column="password_hash")
    last_login = models.DateTimeField(blank=True, null=True)
    account_role = models.CharField(max_length=20, choices=AccountRole.choices)
    account_status = models.CharField(
        max_length=20,
        choices=AccountStatus.choices,
        default=AccountStatus.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        managed = False
        db_table = "users"
        verbose_name = "User"
        verbose_name_plural = "Users"

    def __str__(self):
        return f"{self.email} ({self.account_role})"

    @property
    def is_active(self):
        """Return True only when the account status is ACTIVE."""
        return self.account_status == self.AccountStatus.ACTIVE

    @property
    def is_staff(self):
        """Allow active ADMIN accounts into Django Admin."""
        return self.account_role == self.AccountRole.ADMIN and self.is_active

    @property
    def is_superuser(self):
        """Treat active ADMIN accounts as superusers without extra permission tables."""
        return self.account_role == self.AccountRole.ADMIN and self.is_active

    @property
    def is_candidate(self):
        return self.account_role == self.AccountRole.CANDIDATE

    @property
    def is_recruiter(self):
        return self.account_role == self.AccountRole.RECRUITER

    @property
    def is_admin(self):
        return self.account_role == self.AccountRole.ADMIN

    def has_perm(self, perm, obj=None):
        """Grant permissions strictly to active ADMIN accounts."""
        return self.is_superuser

    def has_module_perms(self, app_label):
        """Grant module access strictly to active ADMIN accounts."""
        return self.is_superuser


class Candidate(models.Model):
    """Minimal candidate profile record mapped to `candidates` (expanded in Feature 03)."""

    candidate_id = models.BigAutoField(primary_key=True)
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        db_column="user_id",
        related_name="candidate_profile",
    )
    full_name = models.CharField(max_length=150)

    class Meta:
        managed = False
        db_table = "candidates"
        verbose_name = "Candidate"
        verbose_name_plural = "Candidates"

    def __str__(self):
        return self.full_name
