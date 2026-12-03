# Feature 02 — Authentication & Single-Role Access Control

- **Feature ID**: `02`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/02_authentication.md`
- **Dependencies**: Feature 01 (`01_project_foundation.md` — `COMPLETED`)

---

## 1. Feature Objective

Configure Django's authentication system to work cleanly with the existing `users` table in `hiresphere`, enforce **one role per user account** (`CANDIDATE`, `RECRUITER`, `ADMIN`), provide secure login/logout and candidate registration flows, and build reusable role-based access control (RBAC) decorators and mixins for all future features.

---

## 2. Scope

### In Scope
- Creating the `apps.accounts` Django application and registering `AUTH_USER_MODEL = "accounts.User"` in `config/settings.py`.
- Mapping `User` (custom `AbstractBaseUser` + custom `BaseUserManager`) to the existing `users` table (`managed = False`) and `Candidate` minimal registration creation (`candidates` table, or creating the initial `candidates` record atomically upon candidate signup).
- Running the **initial Django `migrate`** (after `AUTH_USER_MODEL` is set and approved) so Django creates its internal framework tables (`django_migrations`, `django_session`, `django_content_type`, `auth_permission`, `django_admin_log`) without altering any of the 19 existing business tables.
- Implementing:
  - Email + password login (`/accounts/login/`)
  - POST-only logout (`/accounts/logout/`)
  - Candidate account registration (`/accounts/register/candidate/`)
  - Password change for authenticated users (`/accounts/password-change/`)
  - Role-aware post-login redirect and authenticated navbar updates (email, role badge, logout form)
  - Reusable `@role_required(...)` decorator and `RoleRequiredMixin` for views
  - `createsuperuser` support for creating `ADMIN` accounts via CLI
- Documenting explicit SQL queries for user role/status verification in `docs/sql/02_authentication_queries.sql`.

### Out of Scope
- Candidate profile editing and resume file upload (Feature 03).
- Recruiter registration with company details & employment submission (Feature 04 — will reuse `apps.accounts.User` and `@role_required`).
- LinkedIn OAuth integration (Feature 06).
- Admin user management dashboard (Feature 15; though Django Admin `/admin/` becomes usable for `ADMIN` users once `User` and system tables exist).

---

## 3. Functional Requirements

1. **FR-2.1 (Single-Role User Model)**: Every user in `users` must have `email` (unique), hashed password stored in `password_hash`, and **exactly one** `account_role` (`CANDIDATE`, `RECRUITER`, or `ADMIN`) plus `account_status` (`ACTIVE`, `SUSPENDED`, or `PENDING`).
2. **FR-2.2 (Password Security)**: All passwords must be hashed using Django's `make_password()` / PBKDF2 hashers and validated against `AUTH_PASSWORD_VALIDATORS` before saving. Plaintext passwords are never stored or logged.
3. **FR-2.3 (Candidate Registration)**: Visitors can register as a `CANDIDATE` by providing full name, email, and password (with confirmation). Registration runs inside `transaction.atomic()`, creating both the `users` row (`account_role='CANDIDATE'`, `account_status='ACTIVE'`) and the linked `candidates` row (`full_name`).
4. **FR-2.4 (Login & Account Status Enforcement)**:
   - Users log in using `email` and `password`.
   - Only `ACTIVE` users (`account_status == 'ACTIVE'`) may authenticate. `SUSPENDED` or `PENDING` accounts are rejected with a clear, safe message (without leaking whether a wrong password vs. unknown email was entered for invalid credentials).
5. **FR-2.5 (Logout)**: Authenticated users can log out via a CSRF-protected `POST` request to `/accounts/logout/`, clearing their session and redirecting to `/`.
6. **FR-2.6 (Role-Based Access Control)**:
   - Provide `@role_required("CANDIDATE")`, `@role_required("RECRUITER")`, `@role_required("ADMIN")` (and multi-role tuple support for shared views where appropriate, while each *user* still has only one role).
   - Unauthenticated users are redirected to `LOGIN_URL` (`/accounts/login/?next=...`).
   - Authenticated users with the wrong role receive HTTP `403 Forbidden` (rendered cleanly with a Bootstrap 5 `403.html` template).
7. **FR-2.7 (Admin CLI Creation)**: `python manage.py createsuperuser` creates a `users` record with `account_role='ADMIN'` and `account_status='ACTIVE'`.

---

## 4. User Stories

- **As a candidate**, I want to create an account with my name, email, and password so that I can log in and later manage my profile and job applications.
- **As any registered user (Candidate, Recruiter, or Admin)**, I want to log in securely with my email and password and log out safely when finished.
- **As a platform owner / system**, I want every account strictly locked to one role (`CANDIDATE`, `RECRUITER`, or `ADMIN`) so candidates cannot access recruiter pages and vice versa.
- **As a developer/admin**, I want to create an `ADMIN` account via `manage.py createsuperuser` so I can access `/admin/` and verify system setup.

---

## 5. Expected User Interface

- **Navbar (`templates/base/_navbar.html`)**:
  - When anonymous: shows `Login` (`/accounts/login/`) and `Register` (`/accounts/register/candidate/`).
  - When authenticated: displays user email + role badge (`Candidate`, `Recruiter`, or `Admin`), `Change Password` link, and a `POST` `Logout` button inside a `<form>` with `{% csrf_token %}`.
- **Login Page (`templates/accounts/login.html`)**:
  - Clean centered Bootstrap 5 card with `Email`, `Password`, CSRF token, validation error display, and links to Candidate Registration (plus a subtle note/link for Recruiter Registration coming in Feature 04).
- **Candidate Registration Page (`templates/accounts/register_candidate.html`)**:
  - Centered Bootstrap 5 card with `Full Name`, `Email`, `Password`, `Confirm Password`, field-level validation errors, and link to Login.
- **Change Password Page (`templates/accounts/password_change.html`)**:
  - Bootstrap 5 styled form using Django's `PasswordChangeView` / `PasswordChangeForm`.
- **403 Forbidden Template (`templates/403.html`)**:
  - Clean Bootstrap 5 card explaining insufficient permissions with a button back to `/`.

---

## 6. Backend Logic

### A. Custom `User` Model (`apps/accounts/models.py`)
- Subclasses `AbstractBaseUser` (without `PermissionsMixin` so we do not introduce unused `groups`/`user_permissions` join tables).
- `Meta`: `db_table = "users"`, `managed = False`.
- Fields mapped directly to `users`:
  - `user_id = models.BigAutoField(primary_key=True)`
  - `email = models.EmailField(max_length=255, unique=True)`
  - `password = models.CharField(max_length=255, db_column="password_hash")`
  - `account_role = models.CharField(max_length=20, choices=AccountRole.choices)`
  - `account_status = models.CharField(max_length=20, choices=AccountStatus.choices, default=AccountStatus.PENDING)`
  - `created_at = models.DateTimeField(auto_now_add=True)`
- `last_login` handling: **Option B (Approved)** — add `last_login DATETIME NULL` to `users` via a controlled, non-destructive `ALTER TABLE` migration (`0002_add_users_last_login.py`), allowing `AbstractBaseUser.last_login` to be stored natively in MariaDB with zero data loss and full rollback support (`ALTER TABLE users DROP COLUMN IF EXISTS last_login;`).
- `UserManager(BaseUserManager)`:
  - `create_user(email, password=None, account_role=AccountRole.CANDIDATE, account_status=AccountStatus.ACTIVE, **extra_fields)`: normalizes email (`normalize_email`), validates `account_role` is in `('CANDIDATE', 'RECRUITER', 'ADMIN')`, hashes password via `set_password()`.
  - `create_superuser(email, password=None, **extra_fields)`: forces `account_role=AccountRole.ADMIN` and `account_status=AccountStatus.ACTIVE`.
- Auth helper properties & methods on `User`:
  - `is_active`: `return self.account_status == self.AccountStatus.ACTIVE`
  - `is_staff`: `return self.account_role == self.AccountRole.ADMIN and self.is_active`
  - `is_superuser`: `return self.account_role == self.AccountRole.ADMIN and self.is_active`
  - `has_perm(perm, obj=None)` / `has_module_perms(app_label)`: `return self.is_superuser`
  - `is_candidate`, `is_recruiter`, `is_admin` convenience properties.

### B. Minimal `Candidate` Model Reference (`apps/accounts/models.py`)
- Mapped to `candidates` (`managed = False`) with `OneToOneField(User, on_delete=models.CASCADE, db_column="user_id")` and `full_name` so Candidate registration atomically creates both `users` and `candidates` rows (full profile fields & resume upload are completed in Feature 03).

### C. Registration & Login Views (`apps/accounts/views.py`)
- **CandidateRegistrationView**:
  - Redirects already-authenticated users to `/`.
  - Validates email uniqueness (case-insensitive check normalized to lowercase) and password rules.
  - Inside `transaction.atomic()`: creates `User(account_role='CANDIDATE', account_status='ACTIVE')` and `Candidate(user=user, full_name=...)`.
  - Logs user in (or redirects to login with success flash message) and redirects to `/`.
- **UserLoginView**:
  - Uses Django `LoginView` with custom `EmailAuthenticationForm` (`AuthenticationForm` subclass checking `account_status` cleanly).
  - Supports safe `next` redirect (`url_has_allowed_host_and_scheme` handled automatically by Django's `LoginView`).
- **UserLogoutView**:
  - Django `LogoutView` (accepts `POST` only in Django 6.x) redirecting to `/`.
- **RBAC Utilities (`apps/accounts/permissions.py`)**:
  - `role_required(*allowed_roles)`: decorator checking `request.user.is_authenticated` (redirects to login) and `request.user.account_role in allowed_roles` (raises `PermissionDenied` -> HTTP 403).
  - `RoleRequiredMixin`: class-based view equivalent using `LoginRequiredMixin` + `UserPassesTestMixin` raising `PermissionDenied` on role mismatch.

---

## 7. Database Tables Involved

| Table | Role in Feature 02 | Managed by Django? |
|---|---|---|
| `users` | Stores email, `password_hash`, `account_role`, `account_status`, `created_at` | `managed = False` (existing schema) |
| `candidates` | Stores `candidate_id`, `user_id`, `full_name` on candidate signup | `managed = False` (existing schema) |
| `django_migrations`, `django_session`, `django_content_type`, `auth_permission`, `django_admin_log` | Django built-in sessions, admin logs, and content types created on initial `migrate` | Yes (Django built-in apps) |

---

## 8. Relationships and Constraints

- `users.email`: `UNIQUE` constraint enforced at DB level + case-insensitive normalized validation in forms.
- `users.account_role`: `ENUM('CANDIDATE', 'RECRUITER', 'ADMIN')` enforces single role per account at the database level.
- `users.account_status`: `ENUM('ACTIVE', 'SUSPENDED', 'PENDING')`.
- `candidates.user_id`: `UNIQUE` + `FOREIGN KEY REFERENCES users(user_id)` establishes a strict **1:1 relationship** between a `CANDIDATE` user and their candidate profile.
- `users` -> `candidates` creation uses `transaction.atomic()` so a failed `candidates` insert never leaves an orphaned `users` row.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/accounts/login/` | `accounts:login` | `UserLoginView` | Public (anonymous or redirects if logged in) |
| `/accounts/logout/` | `accounts:logout` | `UserLogoutView` | Authenticated (`POST` only) |
| `/accounts/register/candidate/` | `accounts:register_candidate` | `CandidateRegistrationView` | Public |
| `/accounts/password-change/` | `accounts:password_change` | `UserPasswordChangeView` | Authenticated |
| `/accounts/password-change/done/` | `accounts:password_change_done` | `UserPasswordChangeDoneView` | Authenticated |

---

## 10. Forms and Validation Rules

1. **`CandidateRegistrationForm`**:
   - `full_name`: Required, stripped, max 150 chars, non-empty after `.strip()`.
   - `email`: Required, valid email format, lowercased/normalized, checked for uniqueness against `User.objects.filter(email__iexact=email)`.
   - `password1`, `password2`: Required, must match, validated with Django's `validate_password()`.
2. **`EmailAuthenticationForm`**:
   - `username` (labeled `Email`, `EmailField`), `password`: validates credentials and checks `account_status`:
     - If `SUSPENDED`: shows `"This account has been suspended. Please contact support."`
     - If `PENDING`: shows `"This account is pending activation."`
     - Otherwise invalid email/password gives generic `"Please enter a correct email and password."` (preventing user enumeration).

---

## 11. Security Considerations

- **Password Hashing**: PBKDF2-SHA256 via Django's `set_password()` written to `users.password_hash`.
- **CSRF Protection**: All forms (`login`, `logout`, `register`, `password_change`) require `{% csrf_token %}`; logout is strictly `POST`-only.
- **Open Redirect Prevention**: `LoginView` validates `?next=` URLs against `ALLOWED_HOSTS`.
- **Role Escalation Prevention**: Candidate registration hardcodes `account_role='CANDIDATE'` in backend logic—never reading `account_role` from POST form data.
- **Suspended User Enforcement**: `is_active` checks `account_status == 'ACTIVE'`; suspended users cannot log in.
- **Session Security**: Uses Django `django_session` table (`SESSION_COOKIE_HTTPONLY = True` by default).

---

## 12. Edge Cases

1. **Duplicate Email With Different Casing** (`User@Example.com` vs `user@example.com`): Email is normalized to lowercase on registration and login lookup.
2. **Database IntegrityError Race Condition**: If two simultaneous requests register the same email, `IntegrityError` is caught cleanly and turned into a form validation error rather than a `500` crash.
3. **Already Logged-In User Visiting `/accounts/login/` or `/accounts/register/candidate/`**: Redirects gracefully to `/`.
4. **Candidate Missing `candidates` Row**: If an existing DB row was inserted manually in `users` without a `candidates` row, registration creates both atomically; Feature 03 will also handle defensive profile retrieval (`get_or_create` fallback if needed).
5. **MariaDB `last_login` Update on `login()`**: Prevented from crashing if `last_login` is not in `users` (depending on Option A vs Option B approval below).
6. **Django `TestCase` Database Creation**: Running DB tests requires `hiresphere_user` to have privileges on `test_hiresphere.*` on MariaDB (never touching `hiresphere`).

---

## 13. Dependencies

- Feature 01 (`apps.core`, `templates/base/base.html`, MariaDB connectivity).
- `hiresphere_user@localhost` privilege on `test_hiresphere.*` for running Django automated tests.

---

## 14. Testing Scenarios

1. **Candidate Registration**:
   - Valid signup creates 1 `User` (`account_role='CANDIDATE'`, `account_status='ACTIVE'`, hashed password in `password_hash`) and 1 linked `Candidate` row.
   - Duplicate email (including mixed-case) fails validation and does not create a duplicate record.
   - Weak or mismatched password fails validation.
2. **Login & Logout**:
   - Valid `ACTIVE` user logs in via email/password and redirects properly.
   - Invalid password fails with generic error.
   - `SUSPENDED` and `PENDING` users cannot log in.
   - `GET /accounts/logout/` returns `405 Method Not Allowed`; `POST /accounts/logout/` logs out and redirects.
3. **Single-Role & RBAC Enforcement**:
   - `@role_required("RECRUITER")` redirects anonymous user to login (`302`), returns `403` for a logged-in `CANDIDATE`, and allows `RECRUITER`.
   - `@role_required("ADMIN")` returns `403` for `CANDIDATE` and `RECRUITER`, and allows `ADMIN`.
   - Registration POST payload attempting to pass `account_role=ADMIN` is ignored; created user remains `CANDIDATE`.
4. **Password Change & Superuser Creation**:
   - Authenticated user can change password and log in with the new password.
   - `User.objects.create_superuser(...)` creates an `ADMIN` user with `is_staff=True` and `is_superuser=True`.

---

## 15. Acceptance Criteria

- [x] `AUTH_USER_MODEL = "accounts.User"` is configured and `manage.py check` passes with zero errors.
- [x] Initial `migrate` creates only Django's system tables (`django_migrations`, `django_session`, `django_content_type`, `auth_permission`, `django_admin_log`) without altering or dropping any of the 19 `hiresphere` tables.
- [x] Candidate registration, login, `POST` logout, and password change work end-to-end with Bootstrap 5 templates.
- [x] `@role_required` and `RoleRequiredMixin` enforce strict single-role access (`403` on role mismatch, `302` to login when unauthenticated).
- [x] `docs/sql/02_authentication_queries.sql` documents explicit MariaDB SQL queries for user/role/status inspection.
- [x] All Feature 02 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/accounts/__init__.py`
- `apps/accounts/apps.py`
- `apps/accounts/models.py`
- `apps/accounts/managers.py`
- `apps/accounts/forms.py`
- `apps/accounts/views.py`
- `apps/accounts/urls.py`
- `apps/accounts/permissions.py`
- `apps/accounts/admin.py`
- `apps/accounts/migrations/__init__.py`
- `apps/accounts/migrations/0001_initial.py` (unmanaged `User` & `Candidate` state + safe `CREATE TABLE IF NOT EXISTS` for `test_hiresphere`)
- `apps/accounts/migrations/0002_add_users_last_login.py` (controlled non-destructive `ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login DATETIME NULL`)
- `apps/accounts/tests.py`
- `templates/accounts/login.html`
- `templates/accounts/register_candidate.html`
- `templates/accounts/password_change.html`
- `templates/accounts/password_change_done.html`
- `templates/403.html`
- `docs/sql/02_authentication_queries.sql`

### Modified
- `config/settings.py` (add `apps.accounts`, `AUTH_USER_MODEL`, `LOGIN_URL`, `LOGIN_REDIRECT_URL`, `LOGOUT_REDIRECT_URL`)
- `config/urls.py` (include `apps.accounts.urls`)
- `templates/base/_navbar.html` (wire Login, Register, user badge, Change Password, POST Logout)
- `docs/FEATURE_ROADMAP.md` (update Feature 02 status)

---

## Design Decisions & Approved Schema Change

1. **`users.last_login` (Option B Approved)**:
   - **Why required**: Django's `AbstractBaseUser` and `login()` update `users.last_login` on authentication.
   - **Affected table**: `users` (`0` existing rows).
   - **Data loss risk**: None (adds a nullable `DATETIME` column).
   - **Migration SQL**:
     ```sql
     ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login DATETIME NULL AFTER password_hash;
     ```
   - **Rollback SQL**:
     ```sql
     ALTER TABLE users DROP COLUMN IF EXISTS last_login;
     ```
2. **Account Status & Recruiter Approval Clarification**:
   - Newly registered Candidates and Recruiters receive `users.account_status = 'ACTIVE'` so they can log in (`SUSPENDED` blocks login).
   - Note for Features 06 & 07: Recruiters can still post internal jobs even if `recruiters.approval_status` is unapproved (`PENDING`), with their verification/approval status clearly displayed on the posting/dashboard.
3. **Test Database (`test_hiresphere`)**: Privileges granted by user.
4. **Feature Boundary**: Approved (Candidate registration in Feature 02; Recruiter registration + company/employment in Feature 04).
