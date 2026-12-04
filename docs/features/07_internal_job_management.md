# Feature 07 — Internal Job Management & Status History

- **Feature ID**: `07`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/07_internal_job_management.md`
- **Dependencies**: Feature 05 (`COMPLETED`), Feature 06 (`COMPLETED`)

---

## 1. Feature Objective

Introduce the `apps.jobs` module for internal job postings using the existing `jobs`, `internal_jobs`, and `job_status_history` tables. Enforce that **only verified/approved recruiters** can post internal jobs, lock every posting strictly to the recruiter's **verified company** (never letting them pick/change an arbitrary company), allow recruiters to manage only their own postings, and record every status change transactionally in `job_status_history`.

---

## 2. Scope

### In Scope
- Creating `apps.jobs` with `Job`, `InternalJob`, and `JobStatusHistory` models (`managed = False`, plus `SeparateDatabaseAndState` with `CREATE TABLE IF NOT EXISTS` in `apps/jobs/migrations/0001_initial.py` for `test_hiresphere` compatibility).
- Verified-Recruiter Access Control (`VerifiedRecruiterMixin` using `can_post_internal_jobs` from Feature 06):
  - Blocks unapproved/unverified recruiters (`403 Forbidden`) and non-recruiters (`403 Forbidden` / `302` to login).
- Recruiter Job Management Dashboard (`/jobs/recruiter/manage/`):
  - Lists all internal jobs posted by the logged-in recruiter (`ACTIVE`, `CLOSED`, `INACTIVE`, `EXPIRED`) with quick Edit and Status Change actions.
- Create Internal Job (`/jobs/recruiter/create/`):
  - Single locked company assignment: automatically binds on the server to the recruiter's single verified active company (`get_verified_company(recruiter)`). No company dropdown is exposed; the company is displayed read-only.
  - Atomically inserts `Job` (`origin_type='INTERNAL'`, `status='ACTIVE'`), `InternalJob`, and initial `JobStatusHistory` (`old_status=None`, `new_status='ACTIVE'`).
- Single-Verified-Company Enforcement (`apps/accounts/views.py` — `AdminEmploymentReviewView`):
  - If a recruiter wants to change companies, they submit a new employment claim; when Admin approves the new claim (`VERIFIED`), any previous `VERIFIED` `RecruiterEmployment` row for that recruiter is automatically removed inside the transaction (historical `internal_jobs` remain intact).
- Edit Internal Job (`/jobs/recruiter/<int:job_id>/edit/`):
  - Restricted strictly to the owning verified recruiter (`internal_detail.posted_by == recruiter` and verified for that company).
  - Company cannot be changed after creation.
- Update Job Status (`POST /jobs/recruiter/<int:job_id>/status/`):
  - Transitions between `ACTIVE`, `CLOSED`, and `INACTIVE` with optional `change_reason`, logging every transition in `job_status_history` inside `transaction.atomic()`.
- Public Internal Job Detail Page (`/jobs/<int:job_id>/`):
  - Publicly displays `ACTIVE` internal jobs (and shows `CLOSED`/`INACTIVE`/`EXPIRED` jobs to the owning recruiter or `ADMIN` with clear status badge + status history timeline).
- Updating `templates/companies/company_detail.html` (`Open Positions` section) to display `ACTIVE` internal jobs posted for that company, and updating `templates/accounts/recruiter_dashboard.html` & `templates/base/_navbar.html` with `"Manage My Jobs"` / `"Post Job"` links for verified recruiters.
- Explicit SQL queries in `docs/sql/07_internal_job_queries.sql`.

### Out of Scope
- External job aggregation (`job_sources`, `external_jobs`, `fetch_logs` — Feature 08).
- Rule-based keyword classification (`role_categories`, `keywords`, `job_categories` — Feature 09).
- Unified internal + external job search & filtering (Feature 10 — though `/jobs/<job_id>/` introduces the job detail page cleanly).
- Candidate bookmarking (Feature 11) and job applications (Feature 12).

---

## 3. Functional Requirements

1. **FR-7.1 (Verified Recruiter Gate)**:
   - Only active `RECRUITER` users who pass `can_post_internal_jobs(user)` (`approval_status == 'APPROVED'` and at least one `VERIFIED` employment on an `ACTIVE` company) may create, edit, or change status on internal jobs.
   - `PENDING` or `REJECTED` recruiters are blocked (`403 Forbidden` on posting/management routes, and posting buttons are hidden/disabled on the Recruiter Dashboard).
2. **FR-7.2 (Single Locked Company Rule)**:
   - A recruiter can hold **at most one** verified company at a time. When a recruiter submits a new company claim and an Admin approves it (`VERIFIED`), their previous `VERIFIED` `RecruiterEmployment` record is removed automatically.
   - `InternalJobForm` never exposes a company selector; the server assigns `company = get_verified_company(recruiter)` on creation, and `company` is immutable on edit.
3. **FR-7.3 (Internal Job Creation & Class-Table Subtype)**:
   - Creating a job inserts:
     1. `jobs`: `title`, `description`, `location`, `job_type`, `experience_level`, `origin_type='INTERNAL'`, `status='ACTIVE'`, `posted_at=now`, `expires_at` (derived from `closing_date` end-of-day if provided, else `None`).
     2. `internal_jobs`: `job` (1:1 PK), `company` (locked verified company), `posted_by` (current `Recruiter`), `closing_date`, `salary_min`, `salary_max`.
     3. `job_status_history`: `job`, `old_status=None`, `new_status='ACTIVE'`, `change_reason='Initial internal job posting'`.
4. **FR-7.4 (Recruiter Ownership & Editing)**:
   - Only the owning recruiter (`internal_detail.posted_by == recruiter`, while still verified on that active company) can edit the job's title, description, location, type, experience level, closing date, and salary range.
   - Other recruiters (even at the same company) and non-recruiters receive `403 Forbidden`.
5. **FR-7.5 (Status Lifecycle & Audit History)**:
   - Owning recruiters can transition job status among `ACTIVE`, `CLOSED`, and `INACTIVE` via CSRF-protected `POST` with an optional `change_reason`.
   - Every valid transition updates `jobs.status` and appends a row to `job_status_history` inside `transaction.atomic()`. No-op transitions (`old_status == new_status`) are rejected cleanly without cluttering history.
6. **FR-7.6 (Public Job Detail & Company Open Positions)**:
   - `ACTIVE` internal jobs are visible at `/jobs/<int:job_id>/` and listed under `"Open Positions"` on `/companies/<int:company_id>/`.
   - Non-active (`CLOSED`, `INACTIVE`, `EXPIRED`) internal jobs return `404` to public/candidates/other recruiters, while remaining visible (with status badge and history) to the owning recruiter and `ADMIN`.

---

## 4. User Stories

- **As a verified recruiter**, I want to post internal jobs for my verified company, edit their details, close filled positions, and review their status history.
- **As an unverified/pending recruiter**, I should be prevented from posting jobs until my LinkedIn identity and employment claim are verified.
- **As the platform**, I must guarantee a recruiter cannot switch or spoof the company on a job posting.
- **As a visitor or candidate**, I want to view open internal jobs on a company's profile page and inspect full job details (salary, location, experience level, closing date, description).

---

## 5. Expected User Interface

- **Navbar (`templates/base/_navbar.html`)**:
  - For `RECRUITER` users: `"Manage Jobs"` link (`/jobs/recruiter/manage/`).
- **Recruiter Dashboard (`templates/accounts/recruiter_dashboard.html`)**:
  - Update the `"Verified Recruiter"` alert with direct buttons: `"Post New Job"` (`/jobs/recruiter/create/`) and `"Manage My Jobs"` (`/jobs/recruiter/manage/`).
- **Manage My Jobs (`templates/jobs/recruiter_job_list.html`)**:
  - Status filter pills (`All`, `Active`, `Closed`, `Inactive`, `Expired`), `"Post New Job"` button, and table showing Title (link to detail), Company, Job Type, Closing Date, Status badge, and actions (`Edit`, `Close` / `Reopen` / `Deactivate`).
- **Internal Job Form (`templates/jobs/internal_job_form.html`)**:
  - Displays `"Posting Company"` as a locked read-only badge/card so the recruiter clearly sees company locking.
  - Fields: `Title`, `Job Type`, `Experience Level`, `Location`, `Salary Min`, `Salary Max`, `Closing Date`, `Description`.
- **Internal Job Detail (`templates/jobs/job_detail.html`)**:
  - Header with title, company link, `INTERNAL` badge, status badge, job type, experience level, location, salary range, posted/closing dates, and placeholder disabled buttons for `"Apply (Feature 12)"` and `"Save Job (Feature 11)"`.
  - Job description card.
  - `"Status History"` timeline card shown only to the owning recruiter or `ADMIN`.
- **Company Detail (`templates/companies/company_detail.html`)**:
  - `"Open Positions"` card lists `ACTIVE` internal jobs at that company with links to `/jobs/<job_id>/`.

---

## 6. Backend Logic

1. **Models (`apps/jobs/models.py`)**:
   - `Job`: `job_id` (PK), `title`, `description`, `location`, `job_type`, `experience_level`, `origin_type`, `status`, `posted_at`, `expires_at`, `created_at`, `updated_at` (`managed = False`, `db_table = "jobs"`).
   - `InternalJob`: `job = OneToOneField(Job, primary_key=True, db_column="job_id", related_name="internal_detail")`, `company = ForeignKey(Company, db_column="company_id", related_name="internal_jobs")`, `posted_by = ForeignKey(Recruiter, db_column="posted_by", related_name="posted_internal_jobs")`, `closing_date`, `salary_min`, `salary_max` (`managed = False`, `db_table = "internal_jobs"`).
   - `JobStatusHistory`: `history_id` (PK), `job = ForeignKey(Job, db_column="job_id", related_name="status_history")`, `old_status`, `new_status`, `changed_at`, `change_reason` (`managed = False`, `db_table = "job_status_history"`).
2. **Permissions (`apps/jobs/permissions.py`)**:
   - `VerifiedRecruiterMixin(LoginRequiredMixin, UserPassesTestMixin)`: uses `can_post_internal_jobs(request.user)` (`302` if anonymous, `403` otherwise).
   - `InternalJobOwnerMixin(VerifiedRecruiterMixin)`: checks `job.origin_type == 'INTERNAL'` and `job.internal_detail.posted_by.user_id == request.user.user_id` AND that the recruiter's employment for `job.internal_detail.company` is still `VERIFIED` (and company is `ACTIVE`).
3. **Service / Transactional Helpers (`apps/jobs/services.py` or `views.py`)**:
   - `create_internal_job(...)` and `change_job_status(job, new_status, reason)` wrapped in `transaction.atomic()` so `jobs`, `internal_jobs`, and `job_status_history` always stay consistent.
4. **Company Detail Context (`apps/companies/views.py`)**:
   - Query `ACTIVE` `InternalJob`s for `company` (`select_related("job")`) and pass `open_internal_jobs` to `company_detail.html`.

---

## 7. Database Tables Involved

| Table | Role in Feature 07 | Schema Change Needed? |
|---|---|---|
| `jobs` | Base job record (`INTERNAL`, `ACTIVE`/`CLOSED`/`INACTIVE`/`EXPIRED`) | **No** |
| `internal_jobs` | 1:1 subtype linking `job_id` to `company_id` and `posted_by` (`recruiter_id`), plus salary/closing date | **No** |
| `job_status_history` | Append-only audit log of every job status transition | **No** |
| `companies`, `recruiters`, `recruiter_employments` | Verified-recruiter check and locked company resolution | **No** |

---

## 8. Relationships and Constraints

- `jobs (1) <--- (1) internal_jobs`: shared primary key `job_id` (`internal_jobs.job_id` FK -> `jobs.job_id`).
- `companies (1) <--- (N) internal_jobs`: `company_id` FK -> `companies.company_id`.
- `recruiters (1) <--- (N) internal_jobs`: `posted_by` FK -> `recruiters.recruiter_id`.
- `jobs (1) <--- (N) job_status_history`: `job_id` FK -> `jobs.job_id`.
- `ENUM` constraints enforced by MariaDB on `job_type`, `experience_level`, `origin_type`, `status`, `old_status`, `new_status`.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/jobs/<int:job_id>/` | `jobs:job_detail` | `JobDetailView` | Public (`ACTIVE` only) / Owner or `ADMIN` (all) |
| `/jobs/recruiter/manage/` | `jobs:recruiter_job_list` | `RecruiterJobListView` | Verified `RECRUITER` only |
| `/jobs/recruiter/create/` | `jobs:internal_job_create` | `InternalJobCreateView` | Verified `RECRUITER` only |
| `/jobs/recruiter/<int:job_id>/edit/` | `jobs:internal_job_edit` | `InternalJobUpdateView` | Owning verified `RECRUITER` only |
| `/jobs/recruiter/<int:job_id>/status/` | `jobs:internal_job_status` | `InternalJobStatusUpdateView` | Owning verified `RECRUITER` only (`POST`) |

---

## 10. Forms and Validation Rules

1. **`InternalJobForm`**:
   - No `company` input field (always locked to `get_verified_company(recruiter)` on create and immutable on edit).
   - `title`: Required, stripped, `1..255` chars.
   - `job_type`: Required `ChoiceField` (`FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERNSHIP`, `REMOTE`).
   - `experience_level`: Required `ChoiceField` (`ENTRY_LEVEL`, `JUNIOR`, `MID_LEVEL`, `SENIOR`, `EXPERIENCED`).
   - `location`: Optional, stripped, max `200` chars.
   - `salary_min`, `salary_max`: Optional `DecimalField(max_digits=12, decimal_places=2)`, must be `>= 0`; if both provided, `salary_min <= salary_max`.
   - `closing_date`: Optional `DateField` (`<input type="date">`); if provided on create (or when reopening), cannot be in the past (`< timezone.localdate()`).
   - `description`: Required, stripped, non-empty.
2. **`JobStatusUpdateForm`** (for `POST /status/`):
   - `new_status`: Required in `("ACTIVE", "CLOSED", "INACTIVE")`.
   - `change_reason`: Optional string, stripped, max `255` chars.

---

## 11. Security Considerations

- **Verified Recruiter Gate**: Unapproved (`PENDING`/`REJECTED`), LinkedIn-unverified, or deactivated recruiters cannot access create/edit/status endpoints (`403 Forbidden`).
- **Company Spoofing Prevention**: `InternalJobForm` accepts no `company` field at all; `InternalJobCreateView` resolves `company` strictly from `get_verified_company(recruiter)`, and `InternalJobUpdateView` never modifies `company`.
- **Ownership Check (IDOR Prevention)**: Editing or changing status checks `internal_detail.posted_by == recruiter` AND active verified employment for that company (`403 Forbidden` for any other recruiter).
- **CSRF & Transactional Integrity**: All mutations require `POST` + `{% csrf_token %}` and run inside `transaction.atomic()`.

---

## 12. Edge Cases

1. **Recruiter Approved Previously, Later Rejected or Company Deactivated**: `can_post_internal_jobs(user)` and `InternalJobOwnerMixin` dynamically check current status, blocking posting/editing if verification was revoked or company became `INACTIVE`.
2. **Salary Min Provided Without Salary Max (or Vice Versa)**: Allowed cleanly (e.g., `"From 600000"` or `"Up to 1200000"`); validation triggers only if negative or `salary_min > salary_max`.
3. **Closing Date Today**: Allowed (`closing_date >= today`); only strictly past dates (`< today`) are rejected on creation.
4. **No-Op Status Change**: Submitting `ACTIVE` when job is already `ACTIVE` shows a neutral info message and does **not** insert a duplicate row in `job_status_history`.
5. **Accessing `/jobs/<id>/` for a `CLOSED` or `INACTIVE` Job**: Public/candidates/other recruiters see `404`; the owning recruiter and `ADMIN` see `200` with status badge and status history.

---

## 13. Dependencies

- Feature 02 (`User`, `RoleRequiredMixin`)
- Feature 04 (`Recruiter`, `RecruiterEmployment`)
- Feature 05 (`Company`, `company_detail`)
- Feature 06 (`can_post_internal_jobs`, `get_verified_companies`)

---

## 14. Testing Scenarios

1. **Verified Recruiter Gate & Locked Company**:
   - Anonymous (`302`), `CANDIDATE` (`403`), `ADMIN` (`403`), and `PENDING`/`REJECTED` `RECRUITER` (`403`) are blocked from `/jobs/recruiter/create/`, `/manage/`, `/edit/`, and `/status/`.
   - Verified recruiter with 1 verified company creates an internal job without selecting a company; job is locked to their verified company (`origin_type='INTERNAL'`, `status='ACTIVE'`), and initial `JobStatusHistory` (`None -> ACTIVE`) is created atomically.
   - POST tampering attempting to set `company=<other_company_id>` is rejected or ignored; company remains locked.
2. **Ownership & Editing**:
   - Owning verified recruiter can edit title, salary, closing date, and description (company stays unchanged).
   - Another verified recruiter (even at the same or another company) receives `403` on `/edit/` and `/status/`.
3. **Validation & Status History**:
   - Negative salary, `salary_min > salary_max`, and past `closing_date` fail validation.
   - Closing (`ACTIVE -> CLOSED`) and reopening (`CLOSED -> ACTIVE`) append `JobStatusHistory` rows with `old_status`, `new_status`, and `change_reason`; no-op transition does not create a duplicate history row.
4. **Public Detail & Company Integration**:
   - `ACTIVE` job is visible on `/jobs/<id>/` and on `/companies/<company_id>/` (`Open Positions`); `CLOSED`/`INACTIVE` jobs return `404` to public/candidates and `200` to owner/`ADMIN`.
   - Status history timeline is hidden from public/candidates and visible to owner/`ADMIN`.

---

## 15. Acceptance Criteria

- [x] `Job`, `InternalJob`, and `JobStatusHistory` models map cleanly to `jobs`, `internal_jobs`, and `job_status_history` without modifying the existing MariaDB schema (`makemigrations --check --dry-run` passes with no pending changes).
- [x] Unapproved/unverified recruiters are blocked (`403`) from creating or managing jobs.
- [x] Job postings are strictly locked to the recruiter's verified active company and cannot be reassigned to an unverified company.
- [x] Every internal job creation and status transition atomically writes to `job_status_history`.
- [x] Company detail pages display `ACTIVE` internal openings for that company.
- [x] `docs/sql/07_internal_job_queries.sql` documents explicit MariaDB SQL queries joining `jobs`, `internal_jobs`, `companies`, `recruiters`, and `job_status_history`.
- [x] All Feature 07 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/jobs/__init__.py`
- `apps/jobs/apps.py`
- `apps/jobs/models.py` (`Job`, `InternalJob`, `JobStatusHistory`)
- `apps/jobs/permissions.py` (`VerifiedRecruiterMixin`, `InternalJobOwnerMixin`)
- `apps/jobs/forms.py` (`InternalJobForm`, `JobStatusUpdateForm`)
- `apps/jobs/views.py` (`JobDetailView`, `RecruiterJobListView`, `InternalJobCreateView`, `InternalJobUpdateView`, `InternalJobStatusUpdateView`)
- `apps/jobs/urls.py`
- `apps/jobs/admin.py`
- `apps/jobs/migrations/__init__.py`
- `apps/jobs/migrations/0001_initial.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` for `jobs`, `internal_jobs`, `job_status_history`)
- `apps/jobs/tests.py`
- `templates/jobs/recruiter_job_list.html`
- `templates/jobs/internal_job_form.html`
- `templates/jobs/job_detail.html`
- `docs/sql/07_internal_job_queries.sql`

### Modified
- `config/settings.py` (register `apps.jobs`)
- `config/urls.py` (include `apps.jobs.urls` at `jobs/`)
- `apps/accounts/verification.py` (add `get_verified_company` helper)
- `apps/accounts/views.py` (`AdminEmploymentReviewView`: remove previous `VERIFIED` employment when approving a recruiter's new company claim)
- `apps/accounts/tests.py` (test single-verified-company replacement on approval)
- `apps/companies/views.py` (pass `open_internal_jobs` to `CompanyDetailView`)
- `templates/companies/company_detail.html` (render `open_internal_jobs` under `"Open Positions"`)
- `templates/accounts/recruiter_dashboard.html` (add `"Post New Job"` & `"Manage My Jobs"` buttons when `can_post_jobs`)
- `templates/base/_navbar.html` (add `"Manage Jobs"` link for `RECRUITER` users)
- `docs/FEATURE_ROADMAP.md` (update Feature 07 status)

---

## Approved Design Decisions (Ready for Implementation Approval)

1. **Single Verified Company Lock**: Approved — a recruiter can hold only one verified active company at a time. To switch companies, they submit a new employment claim; once approved, their previous `VERIFIED` `RecruiterEmployment` is automatically removed while historical `internal_jobs` stay intact. No company selector is ever shown on job creation/editing.
2. **Strict Job Poster Ownership**: Approved — only the posting recruiter (`internal_jobs.posted_by`) can edit or change status on a job (not other recruiters at the same company).
3. **`closing_date` → `jobs.expires_at`**: Approved — `closing_date` sets `jobs.expires_at` to `23:59:59` of that date (or `NULL` if blank).
