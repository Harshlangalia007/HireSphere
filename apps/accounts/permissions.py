"""Role-based access control decorators and mixins enforcing single-role access."""

from functools import wraps

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def role_required(*allowed_roles):
    """
    Restrict a function-based view to authenticated users whose `account_role`
    matches one of `allowed_roles`.

    - Unauthenticated users are redirected to `LOGIN_URL` with `?next=`.
    - Authenticated users without an allowed role receive HTTP 403 Forbidden.
    """

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.account_role not in allowed_roles:
                raise PermissionDenied("You do not have permission to access this page.")
            return view_func(request, *args, **kwargs)

        return _wrapped_view

    return decorator


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Mixin for class-based views enforcing single-role authorization."""

    allowed_roles = ()
    raise_exception = True

    def handle_no_permission(self):
        """Redirect anonymous users to login; raise 403 for authenticated role mismatches."""
        if not self.request.user.is_authenticated:
            return redirect_to_login(
                self.request.get_full_path(),
                self.get_login_url(),
                self.get_redirect_field_name(),
            )
        raise PermissionDenied("You do not have permission to access this page.")

    def test_func(self):
        return self.request.user.account_role in self.allowed_roles
