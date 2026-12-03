# Feature 05 — Company Management & Recruiter Associations

- **Feature ID**: `05`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/05_company_management.md`
- **Dependencies**: Feature 01 (`COMPLETED`), Feature 02 (`COMPLETED`), Feature 04 (`COMPLETED`)

---

## 1. Feature Objective

Provide full company profile browsing, creation, editing, status management, and **multi-recruiter-to-company association** views built on the existing `companies` and `recruiter_employments` tables—ensuring multiple recruiters can belong to the same company while protecting company profiles from edits by unverified users.

---

## 2. Scope

### In Scope
- Adding `apps/companies/forms.py`, `apps/companies/views.py`, `apps/companies/urls.py`, and wiring `/companies/` in `config/urls.py`.
- **Company Directory (`/companies/`)**: Public searchable/filterable list of `ACTIVE` companies (with an option for `ADMIN` to filter/view `INACTIVE` companies as well).
- **Company Detail Page (`/companies/<int:company_id>/`)**:
  - Public view: company name, industry, location, clickable website (`http`/`https`), status badge, verified recruiter count, and a `"Claim Employment at This Company"` action for logged-in `RECRUITER` users not yet linked to it.
  - Authorized Team Section (visible only to `ADMIN` or `RECRUITER` users with a `VERIFIED` employment at that company): lists all associated recruiters and their employment verification status (`PENDING`, `VERIFIED`, `REJECTED`).
- **Company Create (`/companies/create/`)**: `ADMIN`-only view to create a new company cleanly with duplicate-name validation.
- **Company Edit (`/companies/<int:company_id>/edit/`)**: Restricted to `ADMIN` or a `RECRUITER` who holds a `VERIFIED` `RecruiterEmployment` record for that company (`company_status == 'ACTIVE'`).
- **Company Status Toggle (`/companies/<int:company_id>/toggle-status/`)**: `ADMIN`-only `POST` endpoint to activate or deactivate a company (`ACTIVE` <-> `INACTIVE`) without deleting records.
- Enhancing `/accounts/recruiter/employment/submit/` to accept optional `?company=<company_id>` pre-selection from a Company Detail page, and linking company names on the Recruiter Dashboard to `/companies/<company_id>/`.
- Explicit SQL queries in `docs/sql/05_company_management_queries.sql`.

### Out of Scope
- Recruiter LinkedIn OAuth verification & employment approval transitions (Feature 06).
- Posting internal jobs for a company (Feature 07 — will build on verified `RecruiterEmployment`).
- Admin global statistics & moderation dashboard (Features 15 & 16).

---

## 3. Functional Requirements

1. **FR-5.1 (Company Directory & Search)**:
   - Anyone (anonymous or logged-in) can browse `ACTIVE` companies at `/companies/` and search by `company_name`, `industry`, or `location` (paginated).
   - Non-admin users never see `INACTIVE` companies in the directory; direct access to an `INACTIVE` company detail page returns `404` for non-admins (or clear inactive notice for admins).
2. **FR-5.2 (Company Profile & Multi-Recruiter Associations)**:
   - Multiple recruiters can be associated with the same `Company` through `recruiter_employments` (a `Many-to-Many` relationship resolved into two `1:N` links with `UNIQUE (recruiter_id, company_id)`).
   - Company Detail shows the count of `VERIFIED` recruiters publicly without exposing recruiter emails or `PENDING`/`REJECTED` claims to the public or candidates.
   - `ADMIN` users and `VERIFIED` recruiters of that company can view the company's associated recruiter list (`email`, `employer_name`, `verification_method`, `verification_status`, `verified_at`).
3. **FR-5.3 (Company Creation & Duplicate Prevention)**:
   - `ADMIN` users can create companies at `/companies/create/`.
   - Case-insensitive duplicate `company_name` (`company_name__iexact`) is rejected cleanly so duplicate company rows are not created.
   - Recruiters create/select companies during employment submission (`/accounts/recruiter/employment/submit/`), optionally pre-filled when clicking `"Join / Claim Company"` on `/companies/<company_id>/`.
4. **FR-5.4 (Authorized Company Editing)**:
   - Only `ADMIN` users OR `RECRUITER` users with a `VERIFIED` `RecruiterEmployment` on that active company can edit its profile (`company_name`, `industry`, `location`, `website`).
   - Pending/rejected recruiters, recruiters at *other* companies, candidates, and anonymous users are denied (`302` if anonymous, `403` if authenticated without permission).
   - Only `ADMIN` users can view/change `company_status` (`ACTIVE` vs. `INACTIVE`).
5. **FR-5.5 (Non-Destructive Company Deactivation)**:
   - Admins can toggle `company_status` (`ACTIVE` <-> `INACTIVE`) via `POST` without deleting the company or breaking foreign keys in `recruiter_employments` or future `internal_jobs`.

---

## 4. User Stories

- **As a visitor or candidate**, I want to browse active companies and view their industry, location, and website so I can learn about employers on HireSphere.
- **As a recruiter**, I want to find my company in the directory and submit an employment claim for it so multiple recruiters from my company share one official company profile.
- **As a verified recruiter at a company**, I want to update my company's industry, location, and website and see which colleagues are associated with our company.
- **As an admin**, I want to create companies, edit any company, inspect all associated recruiters, and deactivate/reactivate companies safely.

---

## 5. Expected User Interface

- **Navbar (`templates/base/_navbar.html`)**:
  - Add `Companies` link pointing to `/companies/` (visible to all users).
- **Company Directory (`templates/companies/company_list.html`)**:
  - Search/filter bar (`q` for name/industry/location; `status` filter visible to `ADMIN` only).
  - `"Add Company"` button (visible to `ADMIN` only).
  - Responsive Bootstrap 5 card/table grid showing company name, industry, location, verified recruiter count, status badge (for admins), and `View Details` link.
- **Company Detail (`templates/companies/company_detail.html`)**:
  - Header card with company name, `ACTIVE`/`INACTIVE` badge, industry, location, external website button, and `"Edit Company"` / `"Deactivate"` actions (shown only when authorized).
  - For logged-in `RECRUITER` users:
    - Shows their own employment claim status badge if already claimed for this company (`PENDING`, `VERIFIED`, or `REJECTED`).
    - Otherwise shows a `"Claim Employment at This Company"` button linking to `/accounts/recruiter/employment/submit/?company=<company_id>`.
  - Associated Recruiters table (rendered only for `ADMIN` or `VERIFIED` recruiters of this company).
  - Placeholder card for `"Open Positions at This Company"` (populated in Feature 07/10).
- **Company Form (`templates/companies/company_form.html`)**:
  - Clean Bootstrap 5 form for creating (`ADMIN`) or editing (`ADMIN` or verified company `RECRUITER`).

---

## 6. Backend Logic

1. **Authorization Helper (`apps/companies/permissions.py` or `views.py`)**:
   - `can_manage_company(user, company)`:
     - Returns `True` if `user.is_authenticated` and (`user.is_admin` OR (`user.is_recruiter` and `company.company_status == 'ACTIVE'` and `RecruiterEmployment.objects.filter(recruiter__user=user, company=company, verification_status='VERIFIED').exists()`)).
2. **Company Views (`apps/companies/views.py`)**:
   - `CompanyListView(ListView)`:
     - Annotates `verified_recruiter_count = Count("recruiter_employments", filter=Q(recruiter_employments__verification_status="VERIFIED"))`.
     - Filters `company_status='ACTIVE'` for non-admins; allows `status` query filter (`ACTIVE`/`INACTIVE`/`ALL`) for `ADMIN`.
     - Filters `q` across `company_name__icontains | industry__icontains | location__icontains`.
     - Paginated (`12` per page).
   - `CompanyDetailView(DetailView)`:
     - Returns `404` if `company.company_status == 'INACTIVE'` and viewer is not `ADMIN`.
     - Computes `can_manage = can_manage_company(request.user, company)`, `my_employment` (if `RECRUITER`), and `team_employments` (loaded only if `can_manage` is `True`).
   - `CompanyCreateView(RoleRequiredMixin, CreateView)`:
     - `allowed_roles = (User.AccountRole.ADMIN,)`.
   - `CompanyUpdateView(LoginRequiredMixin, UserPassesTestMixin, UpdateView)`:
     - Redirects anonymous to login (`handle_no_permission`), raises `PermissionDenied` (`403`) if `not can_manage_company(request.user, company)`.
     - Uses `CompanyAdminForm` (includes `company_status`) for `ADMIN`, and `CompanyForm` (excludes `company_status`) for verified recruiters.
   - `CompanyToggleStatusView(RoleRequiredMixin, View)`:
     - `allowed_roles = (User.AccountRole.ADMIN,)`, `POST`-only, toggles `ACTIVE` <-> `INACTIVE`.
3. **Pre-selecting Company on Employment Claim (`apps/accounts/views.py`)**:
   - Update `RecruiterEmploymentCreateView.get_initial()` so `?company=<id>` safely pre-populates `existing_company` if that `Company` exists and is `ACTIVE`.

---

## 7. Database Tables Involved

| Table | Role in Feature 05 | Schema Change Needed? |
|---|---|---|
| `companies` | Company profiles, search, create, edit, active/inactive toggle | **No** |
| `recruiter_employments` | Multi-recruiter associations, verified count annotations, team authorization | **No** |
| `recruiters` | Links employment rows to recruiter records | **No** |
| `users` | Provides role (`ADMIN`/`RECRUITER`) and email for authorized team views | **No** |

---

## 8. Relationships and Constraints

- `companies (1) <--- (N) recruiter_employments (N) ---> (1) recruiters`: models the **Many-to-Many** association between companies and recruiters with verification attributes (`employer_name`, `verification_method`, `verification_status`, `verified_at`).
- `uq_recruiter_company (recruiter_id, company_id)`: ensures a recruiter can hold at most one employment association row per company.
- Case-insensitive duplicate `company_name` validation in `CompanyForm` prevents accidental duplicate companies during creation and editing.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/companies/` | `companies:company_list` | `CompanyListView` | Public |
| `/companies/create/` | `companies:company_create` | `CompanyCreateView` | `ADMIN` only |
| `/companies/<int:company_id>/` | `companies:company_detail` | `CompanyDetailView` | Public (`ACTIVE` only) / `ADMIN` (all) |
| `/companies/<int:company_id>/edit/` | `companies:company_edit` | `CompanyUpdateView` | `ADMIN` or `VERIFIED` recruiter of company |
| `/companies/<int:company_id>/toggle-status/` | `companies:company_toggle_status` | `CompanyToggleStatusView` | `ADMIN` only (`POST`) |

---

## 10. Forms and Validation Rules

1. **`CompanyForm`** (and `CompanyAdminForm` adding `company_status`):
   - `company_name`: Required, stripped, `1..200` chars; rejects case-insensitive match against another `Company` (`exclude(pk=self.instance.pk)`).
   - `industry`: Optional, stripped, max `100` chars.
   - `location`: Optional, stripped, max `150` chars.
   - `website`: Optional `URLField` (`max_length=255`, `http`/`https` schemes only).
   - `company_status` (`CompanyAdminForm` only): Required `ChoiceField` (`ACTIVE`, `INACTIVE`).

---

## 11. Security Considerations

- **Least-Privilege Company Editing**: Unverified (`PENDING` or `REJECTED`) recruiters and recruiters from unrelated companies cannot edit a company (`403 Forbidden`).
- **Privacy of Pending/Team Lists**: Public users and candidates only see the aggregate count of `VERIFIED` recruiters, never internal recruiter email addresses or rejected claims.
- **No XSS in External Website Links**: `website` accepts only `http://` and `https://` and links render with `rel="noopener noreferrer"`.
- **CSRF Protection**: Create, edit, and status toggle actions require `POST` with `{% csrf_token %}`.
- **Safe Search Queries**: Directory search uses parameterized ORM filters (`icontains`), preventing SQL injection.

---

## 12. Edge Cases

1. **Multiple Recruiters Associated With One Company**: Both Recruiter A and Recruiter B appear in the company's team list once verified; verified count reflects only `VERIFIED` employments (`PENDING` and `REJECTED` are excluded from the public verified count).
2. **Duplicate Company Name on Edit**: Renaming Company B to match Company A (case-insensitively) is rejected; saving Company B without changing its own name succeeds cleanly (`exclude(pk=self.instance.pk)`).
3. **Inactive Company Access**: Deactivating a company hides it from `/companies/` for public/candidates/recruiters, blocks non-admin access (`404`), and keeps all historical `recruiter_employments` intact.
4. **Invalid `?company=` Query Param on Employment Submit**: Non-numeric, non-existent, or inactive `?company=` parameter on `/accounts/recruiter/employment/submit/` is ignored gracefully without crashing.
5. **Verified Recruiter at Inactive Company**: Cannot edit an `INACTIVE` company (`can_manage_company` restricts recruiter edits to `ACTIVE` companies; only `ADMIN` can reactivate/edit an `INACTIVE` company).

---

## 13. Dependencies

- Feature 01 (`templates/base/base.html`)
- Feature 02 (`User`, `RoleRequiredMixin`)
- Feature 04 (`Recruiter`, `Company`, `RecruiterEmployment`, `/accounts/recruiter/employment/submit/`)

---

## 14. Testing Scenarios

1. **Company Directory & Detail**:
   - Public user sees `ACTIVE` companies on `/companies/`, can search by name/industry/location, and does NOT see `INACTIVE` companies.
   - Non-admin visiting an `INACTIVE` company detail gets `404`; `ADMIN` gets `200`.
   - Public detail shows accurate `VERIFIED` recruiter count while hiding team emails from anonymous/candidate/unverified users.
2. **Multi-Recruiter Association**:
   - Multiple recruiters linked to the same company (`1` `VERIFIED`, `1` `PENDING`, `1` `REJECTED`) show `1` verified recruiter publicly and all `3` entries to an `ADMIN` or the `VERIFIED` recruiter.
3. **Authorization & Edit Restrictions**:
   - Anonymous user redirected (`302`) from `/companies/create/` and `/companies/<id>/edit/`.
   - `CANDIDATE`, unrelated `RECRUITER`, and `PENDING` recruiter of the same company receive `403` on `/companies/<id>/edit/`.
   - `VERIFIED` recruiter of the same active company AND `ADMIN` can edit the company (`200` -> `302` redirect); verified recruiter cannot change `company_status`.
   - Duplicate company name (case-insensitive) on create or edit is rejected with validation error.
4. **Admin Create & Status Toggle**:
   - Only `ADMIN` can access `/companies/create/` and `POST /companies/<id>/toggle-status/` (`CANDIDATE`/`RECRUITER` get `403`; `GET` on toggle returns `405`).
   - Deactivating a company preserves its `recruiter_employments` records.
5. **Employment Pre-Selection**:
   - `/accounts/recruiter/employment/submit/?company=<id>` pre-selects the active company in the form; invalid `?company=abc` or inactive ID is ignored safely.

---

## 15. Acceptance Criteria

- [x] Public users can search and view `ACTIVE` companies and see accurate verified recruiter counts.
- [x] Multiple recruiters can associate with the same company via `recruiter_employments`, and authorized users (`ADMIN` or `VERIFIED` company recruiter) can view the company's associated team.
- [x] Company creation (`ADMIN`), company editing (`ADMIN` or `VERIFIED` company recruiter), and non-destructive status toggling (`ADMIN`) enforce strict authorization and duplicate-name checks.
- [x] Unverified (`PENDING`/`REJECTED`) recruiters and candidates cannot edit company profiles.
- [x] `docs/sql/05_company_management_queries.sql` documents explicit MariaDB SQL queries for multi-recruiter company associations and verification summaries.
- [x] All Feature 05 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/companies/forms.py` (`CompanyForm`, `CompanyAdminForm`)
- `apps/companies/permissions.py` (`can_manage_company`, `CompanyManageMixin`)
- `apps/companies/views.py` (`CompanyListView`, `CompanyDetailView`, `CompanyCreateView`, `CompanyUpdateView`, `CompanyToggleStatusView`)
- `apps/companies/urls.py`
- `apps/companies/tests.py`
- `templates/companies/company_list.html`
- `templates/companies/company_detail.html`
- `templates/companies/company_form.html`
- `docs/sql/05_company_management_queries.sql`

### Modified
- `config/urls.py` (include `apps.companies.urls` at `companies/`)
- `apps/accounts/views.py` (pre-fill `existing_company` from `?company=` in `RecruiterEmploymentCreateView`)
- `templates/accounts/recruiter_dashboard.html` (link company names to `companies:company_detail`)
- `templates/base/_navbar.html` (add `Companies` navigation link)
- `docs/FEATURE_ROADMAP.md` (update Feature 05 status)

---

## Approved Design Decisions (Ready for Final Implementation Approval)

1. **Company Edit Authorization**: Approved — `/companies/<id>/edit/` is restricted strictly to `ADMIN` users and `RECRUITER` users with a `VERIFIED` `RecruiterEmployment` for that active company.
2. **Team & Email Privacy**: Approved — recruiter emails and individual employment rows are private and hidden from candidates and public/unverified users (public/candidate view shows only the verified recruiter count); only `ADMIN` and `VERIFIED` recruiters of that company can view the company's associated recruiter list.
3. **Standalone Company Creation**: Approved — `/companies/create/` is restricted to `ADMIN`, while recruiters create or join companies via `/accounts/register/recruiter/` and `/accounts/recruiter/employment/submit/` (with optional `?company=<id>` pre-fill).
