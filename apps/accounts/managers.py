"""Custom user manager for HireSphere single-role User model."""

from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Manager handling normalized email creation and single-role enforcement."""

    use_in_migrations = True

    def create_user(
        self,
        email,
        password=None,
        account_role="CANDIDATE",
        account_status="ACTIVE",
        **extra_fields,
    ):
        """Create and save a HireSphere user with a single validated role."""
        if not email:
            raise ValueError("An email address is required.")

        normalized_email = self.normalize_email(email).strip().lower()
        valid_roles = set(self.model.AccountRole.values)
        if account_role not in valid_roles:
            raise ValueError(f"Invalid account_role '{account_role}'. Must be one of {sorted(valid_roles)}.")

        valid_statuses = set(self.model.AccountStatus.values)
        if account_status not in valid_statuses:
            raise ValueError(
                f"Invalid account_status '{account_status}'. Must be one of {sorted(valid_statuses)}."
            )

        user = self.model(
            email=normalized_email,
            account_role=account_role,
            account_status=account_status,
            **extra_fields,
        )
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        """Create and save an active ADMIN superuser."""
        extra_fields.pop("account_role", None)
        extra_fields.pop("account_status", None)
        if not password:
            raise ValueError("Superusers must have a password.")
        return self.create_user(
            email=email,
            password=password,
            account_role=self.model.AccountRole.ADMIN,
            account_status=self.model.AccountStatus.ACTIVE,
            **extra_fields,
        )
