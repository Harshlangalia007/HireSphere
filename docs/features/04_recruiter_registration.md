# Feature 04 — Recruiter Registration & Employment Submission

- **Feature ID**: `04`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/04_recruiter_registration.md`
- **Dependencies**: Feature 01 (`COMPLETED`), Feature 02 (`COMPLETED`)

---

## 1. Feature Objective

Allow prospective recruiters to register a single-role `RECRUITER` account with their company details and initial employment verification claim, and provide logged-in recruiters with an onboarding/status dashboard where they can track their verification/approval status and submit employment claims without faking verification.

---

## 2. Scope

### In Scope
- Adding the `Recruiter` model in `apps/accounts/models.py` mapped to the existing `recruiters` table (`managed = False`).
- Creating the `apps.companies` app (initial foundation) with `Company` and `RecruiterEmployment` models mapped to `companies` and `recruiter_employments` (`managed = False`, with `SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` migrations for `test_hiresphere` compatibility).
- Implementing Recruiter Registration (`/accounts/register/recruiter/`):
  - Creates `User` (`account_role='RECRUITER'`, `account_status='ACTIVE'`), `Recruiter` (`linkedin_status='NOT_CONNECTED'`, `approval_status='PENDING'`), `Company` (selected existing active company or newly created company), and `RecruiterEmployment` (`verification_status='PENDING'`) inside `transaction.atomic()`.
- Implementing Recruiter Onboarding / Status Dashboard (`/accounts/recruiter/dashboard/`) showing `approval_status`, `linkedin_status`, and submitted employment records.
- Implementing Submit Employment Claim (`/accounts/recruiter/employment/submit/`) so a logged-in recruiter can submit an employment claim for a company while respecting the `UNIQUE (recruiter_id, company_id)` constraint.
- Updating login page and navbar links for Recruiter registration and Recruiter dashboard.
- Documenting explicit MariaDB SQL queries in `docs/sql/04_recruiter_registration_queries.sql`.

### Out of Scope
- Full company profile editing, company directory pages, and multi-recruiter company team management UI (Feature 05).
- Actual LinkedIn OAuth flow and verification transitions (Feature 06).
- Internal job posting and management (Feature 07 — note per your earlier approval, recruiters will be able to post jobs even while unapproved with approval status displayed).
- Admin recruiter approval dashboard (Features 06 & 15).

---

## 3. Functional Requirements

1. **FR-4.1 (Recruiter Account Registration)**:
   - Visitors can register via `/accounts/register/recruiter/` by providing email, password, company selection (or new company details: name, industry, location, website), and claimed employer name.
   - Hardcodes `account_role='RECRUITER'`, `account_status='ACTIVE'`, and `verification_method='MANUAL'` in backend code (standard LinkedIn OIDC only verifies member identity in `recruiters`, while employment verification in `recruiter_employments` is reviewed honestly by Admin in Feature 06).
2. **FR-4.2 (Honest Initial Verification State)**:
   - Every newly registered recruiter starts with `linkedin_status='NOT_CONNECTED'` and `approval_status='PENDING'`.
   - Every submitted `recruiter_employments` record starts with `verification_status='PENDING'`, `verified_at=NULL`, and `checked_at=NULL`.
   - No fake `VERIFIED` or `APPROVED` states are ever created at signup.
3. **FR-4.3 (Company Association on Registration)**:
   - A recruiter may either **select an existing active company** from `companies` or **enter new company details** (`company_name` required, plus optional `industry`, `location`, `website`).
   - If the user enters a new company name instead of choosing an existing one, validation prevents selecting an existing company and simultaneously filling out a conflicting new company name (or cleanly guides the user).
4. **FR-4.4 (Recruiter Status Dashboard)**:
   - Logged-in `RECRUITER` users can view `/accounts/recruiter/dashboard/` showing their account approval status, LinkedIn connection status, and a table of their submitted employment records.
5. **FR-4.5 (Additional Employment Claim Submission)**:
   - Logged-in `RECRUITER` users can submit an additional employment claim for another active company (or new company), enforcing `UNIQUE (recruiter_id, company_id)` cleanly so duplicate claims for the same company are rejected with a clear validation message.
6. **FR-4.6 (Single-Role Authorization)**:
   - Anonymous users visiting recruiter dashboard/employment URLs are redirected to login (`302`).
   - Logged-in `CANDIDATE` or `ADMIN` users visiting recruiter-only routes receive `403 Forbidden`.
   - Already logged-in users (e.g., `CANDIDATE`) visiting `/accounts/register/recruiter/` are redirected away rather than creating a second account while signed in.

---

## 4. User Stories

- **As a recruiter**, I want to register with my work email and company details so I can set up my recruiter account and submit my employment claim for verification.
- **As a recruiter joining an existing company**, I want to pick my company from the existing active companies list instead of creating duplicate company records.
- **As a recruiter**, I want a dashboard showing my current approval status, LinkedIn status, and employment claim status so I know where my verification stands.
- **As a candidate**, I must not be able to access recruiter onboarding or submit recruiter employment claims.

---

## 5. Expected User Interface

- **Navbar (`templates/base/_navbar.html`)**:
  - Anonymous users: `Login`, `Register (Candidate)`, `Recruiter Sign Up` (or dropdown under `Register`).
  - `RECRUITER` users: `Recruiter Dashboard` link alongside email + `RECRUITER` role badge + `Logout`.
- **Login Page (`templates/accounts/login.html`)**:
  - Update footer hint to link directly to `/accounts/register/recruiter/` (`"Register as Recruiter"`).
- **Recruiter Registration Page (`templates/accounts/register_recruiter.html`)**:
  - Bootstrap 5 card divided clearly into:
    1. **Account Credentials**: `Email`, `Password`, `Confirm Password`
    2. **Company Details**: Dropdown `"Select Existing Company"` OR `"New Company"` fields (`Company Name`, `Industry`, `Location`, `Website`)
    3. **Employment Verification Claim**: `Employer Name (as shown on profile/company)` (stored with `verification_method='MANUAL'` and `verification_status='PENDING'`).
- **Recruiter Dashboard (`templates/accounts/recruiter_dashboard.html`)**:
  - Summary cards showing `Approval Status` (`PENDING` / `APPROVED` / `REJECTED`) and `LinkedIn Connection` (`NOT_CONNECTED` / `CONNECTED` / `FAILED`), including a disabled placeholder button `"Connect LinkedIn (Coming in Feature 06)"` and a clear status banner explaining that job posting (Feature 07) is unlocked once verified/approved and locked to the verified company.
  - Table of `Submitted Employment Claims` (`Company`, `Claimed Employer Name`, `Method`, `Status`, `Checked At`, `Verified At`) + `"Submit Another Employment Claim"` button.
- **Employment Claim Submission Page (`templates/accounts/recruiter_employment_form.html`)**:
  - Form for an authenticated recruiter to submit an employment claim for another company.

---

## 6. Backend Logic

1. **`Recruiter` Model (`apps/accounts/models.py`)**:
   - Mapped to `recruiters` (`managed = False`):
     - `recruiter_id` (`BigAutoField`, PK)
     - `user` (`OneToOneField(User, db_column="user_id", related_name="recruiter_profile")`)
     - `linkedin_member_id` (`CharField(max_length=150, unique=True, blank=True, null=True)`)
     - `linkedin_status` (`ENUM`: `NOT_CONNECTED`, `CONNECTED`, `FAILED`)
     - `approval_status` (`ENUM`: `PENDING`, `APPROVED`, `REJECTED`)
     - `linkedin_connected_at` (`DateTimeField(blank=True, null=True)`)
2. **`Company` & `RecruiterEmployment` Models (`apps/companies/models.py`)**:
   - `Company` mapped to `companies` (`managed = False`):
     - `company_id` (`BigAutoField`, PK), `company_name`, `industry`, `location`, `website`, `company_status` (`ACTIVE`/`INACTIVE`), `created_at` (`auto_now_add=True`).
   - `RecruiterEmployment` mapped to `recruiter_employments` (`managed = False`):
     - `employment_id` (`BigAutoField`, PK), `recruiter` (`ForeignKey(Recruiter, db_column="recruiter_id")`), `company` (`ForeignKey(Company, db_column="company_id")`), `employer_name`, `verification_method` (`LINKEDIN`/`MANUAL`), `verification_status` (`PENDING`/`VERIFIED`/`REJECTED`), `verified_at`, `checked_at`.
     - `Meta.constraints` / `unique_together`: `("recruiter", "company")`.
3. **Atomic Recruiter Registration (`RecruiterRegistrationView`)**:
   - Inside `transaction.atomic()`:
     - Create `User` (`RECRUITER`, `ACTIVE`)
     - Create `Recruiter` (`NOT_CONNECTED`, `PENDING`)
     - Resolve or create `Company` (`ACTIVE`)
     - Create `RecruiterEmployment` (`PENDING`)
   - Catch `IntegrityError` cleanly for concurrent duplicate emails or duplicate `(recruiter, company)` pairs.
   - Log user in via `login(request, user)` and redirect to `accounts:recruiter_dashboard`.
4. **Defensive Profile Lookup**:
   - `get_or_create_recruiter_profile(user)` helper (similar to Feature 03's `get_or_create_candidate_profile`) in case an admin created a `RECRUITER` user manually in Django Admin without a `recruiters` row.

---

## 7. Database Tables Involved

| Table | Role in Feature 04 | Schema Change Needed? |
|---|---|---|
| `users` | Stores `RECRUITER` account credentials and `ACTIVE` status | **No** |
| `recruiters` | Stores 1:1 recruiter profile, `linkedin_status`, `approval_status` | **No** |
| `companies` | Stores selected or newly created company details | **No** |
| `recruiter_employments` | Stores recruiter-to-company employment claim and verification status | **No** |

---

## 8. Relationships and Constraints

- `recruiters.user_id` -> `users.user_id` (`1:1`, `UNIQUE`).
- `recruiters.linkedin_member_id` -> `UNIQUE` (nullable; multiple `NULL` values allowed in MariaDB InnoDB).
- `recruiter_employments.recruiter_id` -> `recruiters.recruiter_id` (`N:1`).
- `recruiter_employments.company_id` -> `companies.company_id` (`N:1`).
- `uq_recruiter_company (recruiter_id, company_id)` -> `UNIQUE` constraint preventing duplicate employment records for the same recruiter and company.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/accounts/register/recruiter/` | `accounts:register_recruiter` | `RecruiterRegistrationView` | Public (redirects if already logged in) |
| `/accounts/recruiter/dashboard/` | `accounts:recruiter_dashboard` | `RecruiterDashboardView` | `RECRUITER` only |
| `/accounts/recruiter/employment/submit/` | `accounts:recruiter_employment_submit` | `RecruiterEmploymentCreateView` | `RECRUITER` only |

---

## 10. Forms and Validation Rules

1. **`RecruiterRegistrationForm`**:
   - `email`: Required, valid email, lowercased, checked unique in `User`.
   - `password1`, `password2`: Required, match check + `validate_password()`.
   - `existing_company`: Optional `ModelChoiceField` (`Company.objects.filter(company_status='ACTIVE').order_by('company_name')`).
   - `company_name`: Optional string (`max_length=200`); required if `existing_company` is not selected.
   - `industry`: Optional string (`max_length=100`).
   - `location`: Optional string (`max_length=150`).
   - `website`: Optional `URLField` (`max_length=255`, `http`/`https` schemes only).
   - `employer_name`: Optional string (`max_length=200`); if left blank, defaults to the selected/created company's `company_name`.
   - (`verification_method` is set automatically to `'MANUAL'` on the server—employment verification cannot be faked via client POST data.)
   - **Cross-field validation (`clean`)**:
     - Must choose an `existing_company` OR enter `company_name` (cannot leave both blank, and cannot select an existing company while also filling in a different new `company_name`).
     - If `company_name` matches an existing active company name case-insensitively (`Company.objects.filter(company_name__iexact=...)`), prompt the user to select it from the existing companies dropdown to avoid accidental duplicates.
2. **`RecruiterEmploymentForm`**:
   - Same company selection/creation + `employer_name` validation (with `verification_method='MANUAL'` set automatically).
   - Checks that `(recruiter, selected_company)` does not already exist in `RecruiterEmployment`; if it does, raises a friendly validation error (`"You have already submitted an employment claim for this company."`).

---

## 11. Security Considerations

- **Role Escalation Prevention**: `account_role` is hardcoded to `'RECRUITER'` in backend code; POST tampering is ignored.
- **No Fake Verification**: `approval_status` and `verification_status` always start as `'PENDING'` and `linkedin_status` starts as `'NOT_CONNECTED'`, ignoring any client-supplied status fields.
- **Role-Based Access Control**: `RecruiterDashboardView` and `RecruiterEmploymentCreateView` enforce `RoleRequiredMixin` (`allowed_roles=('RECRUITER',)`), blocking `CANDIDATE`, `ADMIN`, and anonymous users.
- **Safe Company Websites**: `website` accepts only `http://` and `https://` schemes, preventing `javascript:` XSS links.
- **CSRF & Transactions**: Forms require `{% csrf_token %}`; multi-table registration (`users` + `recruiters` + `companies` + `recruiter_employments`) runs inside `transaction.atomic()`.

---

## 12. Edge Cases

1. **Duplicate Email on Recruiter Signup**: Case-insensitive check + `IntegrityError` handling inside `transaction.atomic()` ensures no partial `User` or `Company` row is left behind.
2. **Two Recruiters Registering for the Same Company**: First recruiter creates the `Company`; second recruiter selects it from `existing_company` so both recruiters link cleanly to the same `company_id`.
3. **Recruiter Submitting Duplicate Employment Claim for Same Company**: Blocked gracefully by form validation + `uq_recruiter_company` DB constraint.
4. **Logged-in Candidate Visiting `/accounts/register/recruiter/`**: Redirected away to `/` (a single user account cannot hold both Candidate and Recruiter roles).
5. **Inactive Company**: Only `ACTIVE` companies appear in the `existing_company` selection dropdown.

---

## 13. Dependencies

- Feature 01 (`templates/base/base.html`)
- Feature 02 (`apps.accounts.models.User`, `RoleRequiredMixin`, `LoginView`)

---

## 14. Testing Scenarios

1. **Recruiter Registration Flow**:
   - Registering with a new company creates `User` (`RECRUITER`, `ACTIVE`), `Recruiter` (`NOT_CONNECTED`, `PENDING`), `Company` (`ACTIVE`), and `RecruiterEmployment` (`PENDING`) atomically, and logs the recruiter in.
   - Registering by selecting an existing active company links `RecruiterEmployment` to that existing `company_id` without creating a duplicate company.
   - Tampering with `account_role=ADMIN` or `approval_status=APPROVED` in POST data is ignored.
   - Leaving both `existing_company` and `company_name` blank fails validation.
   - Duplicate email rolls back the entire transaction (no orphan `Company` or `Recruiter` row).
2. **Authorization & RBAC Tests**:
   - Anonymous user redirected (`302`) from `/accounts/recruiter/dashboard/` and `/accounts/recruiter/employment/submit/`.
   - Logged-in `CANDIDATE` and `ADMIN` receive `403 Forbidden` on recruiter dashboard and employment submission routes.
   - Logged-in `CANDIDATE` visiting `/accounts/register/recruiter/` is redirected to `/`.
3. **Additional Employment Submission**:
   - Logged-in `RECRUITER` can submit an employment claim for a second company (`PENDING`).
   - Submitting a duplicate claim for the same company is rejected gracefully without a 500 error.

---

## 15. Acceptance Criteria

- [x] `Recruiter`, `Company`, and `RecruiterEmployment` models map cleanly to `recruiters`, `companies`, and `recruiter_employments` without altering the existing MariaDB schema (`makemigrations --check --dry-run` passes with no pending changes).
- [x] Visitors can register as a `RECRUITER` with either an existing or new company inside an atomic transaction.
- [x] Newly registered recruiters and employment claims start strictly as `PENDING` / `NOT_CONNECTED`.
- [x] Logged-in recruiters can view their status dashboard and submit additional non-duplicate employment claims.
- [x] Candidates, Admins, and anonymous users cannot access recruiter-only endpoints.
- [x] `docs/sql/04_recruiter_registration_queries.sql` documents explicit MariaDB SQL queries joining `users`, `recruiters`, `recruiter_employments`, and `companies`.
- [x] All Feature 04 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/companies/__init__.py`
- `apps/companies/apps.py`
- `apps/companies/models.py` (`Company`, `RecruiterEmployment`)
- `apps/companies/admin.py`
- `apps/companies/migrations/__init__.py`
- `apps/companies/migrations/0001_initial.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` for `companies` & `recruiter_employments`)
- `apps/accounts/migrations/0004_recruiter_model.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` for `recruiters`)
- `templates/accounts/_company_claim_fields.html`
- `templates/accounts/register_recruiter.html`
- `templates/accounts/recruiter_dashboard.html`
- `templates/accounts/recruiter_employment_form.html`
- `docs/sql/04_recruiter_registration_queries.sql`

### Modified
- `config/settings.py` (register `apps.companies`)
- `apps/accounts/models.py` (add `Recruiter`)
- `apps/accounts/forms.py` (add `RecruiterRegistrationForm`, `RecruiterEmploymentForm`)
- `apps/accounts/views.py` (add `RecruiterRegistrationView`, `RecruiterDashboardView`, `RecruiterEmploymentCreateView`)
- `apps/accounts/urls.py` (add recruiter registration, dashboard, and employment routes)
- `apps/accounts/admin.py` (register `Recruiter`)
- `apps/accounts/tests.py` (add Feature 04 tests)
- `templates/accounts/login.html` (link to Recruiter registration)
- `templates/base/_navbar.html` (add Recruiter registration link when anonymous and Recruiter Dashboard link for `RECRUITER` users)
- `docs/FEATURE_ROADMAP.md` (update Feature 04 status)

---

## Approved Design Decisions (Ready for Final Implementation Approval)

1. **Modular App Placement (`Recruiter` in `apps.accounts`, `Company` + `RecruiterEmployment` in `apps.companies`)**: Approved — keeps a clean one-way dependency (`companies -> accounts`) with zero circular imports.
2. **Duplicate Company Prevention During Signup**: Approved — `company_name` is checked case-insensitively (`company_name__iexact`) when creating a new company, prompting the recruiter to select the existing company from the dropdown instead.
3. **Honest Two-Step LinkedIn + Employment Verification Flow**: Approved —
   - Standard LinkedIn OIDC (`openid`, `profile`, `email`) only verifies the recruiter's identity (`recruiters.linkedin_status` in Feature 06) and does **not** return current employer/company fields.
   - Therefore, Feature 04 records submitted company employment claims with `verification_method='MANUAL'` and `verification_status='PENDING'`, displays a disabled `"Connect LinkedIn (Coming in Feature 06)"` placeholder button on the Recruiter Dashboard, and ensures unapproved recruiters remain blocked from posting jobs until verified in Feature 06/07 (with job posting locked to their verified company).
