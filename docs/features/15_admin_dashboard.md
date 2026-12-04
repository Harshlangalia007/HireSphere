# Feature 15 — Admin Management Dashboard

- **Feature ID**: `15`
- **Status**: `AWAITING_APPROVAL`
- **Spec File**: `docs/features/15_admin_dashboard.md`
- **Dependencies**: Features 02–14

---

## 1. Feature Objective

Provide active `ADMIN` users with a cohesive, custom Bootstrap 5 **Admin Management Dashboard** (`/manage/`) complementing Django Admin (`/admin/`), enabling centralized moderation of users, recruiter approvals, companies, role categories & composite-PK keyword weights (`category_keywords`), external ATS sources & fetch logs, and job statuses.

---

## 2. Scope

### In Scope
- Custom admin module in `apps/core/` (`admin_views.py`, `admin_forms.py`, `admin_urls.py`, mapped under `/manage/` in `config/urls.py`) + `templates/admin_panel/*.html`, restricted strictly via `RoleRequiredMixin` (`User.AccountRole.ADMIN`).
- **Admin Dashboard Overview (`GET /manage/`)**:
  - Real-time platform counts (users by role/status, pending recruiter verification claims, active/inactive companies, internal vs. external jobs by status, applications, categories, enabled sources, latest fetch statuses).
- **User Account Moderation (`/manage/users/`, `/manage/users/<int:user_id>/status/`)**:
  - Search/filter users by email, `account_role`, and `account_status` (`ACTIVE`, `PENDING`, `SUSPENDED`).
  - Update user `account_status` cleanly inside `transaction.atomic()` while blocking self-suspension (`request.user.user_id == target_user.user_id`).
- **Category, Keyword & Weight Management (`/manage/classification/`, `/manage/classification/rules/<int:category_id>/<int:keyword_id>/delete/`, `/manage/classification/reclassify/`)**:
  - Solves Django 6.1's `CompositePrimaryKey` Admin limitation by providing direct CRUD for `RoleCategory`, `Keyword`, and weighted `CategoryKeyword` rules (`weight > 0`), plus a one-click `"Reclassify All Jobs"` action (`classify_jobs_queryset`).
- **External Sources & Fetch Logs (`/manage/sources/`, `/manage/sources/<int:source_id>/toggle/`, `/manage/sources/<int:source_id>/sync/`, `/manage/fetch-logs/`)**:
  - Add new `JobSource` records (`PUBLIC_API` / `PARTNER_API`, validated `http`/`https` URL, adapter compatibility indicator), enable/disable sources, inspect `FetchLog` runs & error summaries, and trigger manual single-source sync (`sync_job_source`) safely.
- **Job Moderation (`/manage/jobs/`, `/manage/jobs/<int:job_id>/status/`)**:
  - Filter all internal and external jobs by `origin_type`, `status`, and search text; safely transition job status (`ACTIVE`, `CLOSED`, `EXPIRED`, `INACTIVE`) recording every change in `job_status_history` without deleting rows.
- Cross-links to existing admin pages (`accounts:admin_recruiter_verification`, `companies:company_list`, `companies:company_create`) and adding `"Admin Dashboard"` to `templates/base/_navbar.html` under `user.is_admin`.
- Explicit MariaDB SQL documentation in `docs/sql/15_admin_dashboard_queries.sql`.

### Out of Scope
- Chart.js / analytics visualizations and curated evaluation reporting views (**Feature 16 — DBMS Reporting, Explicit SQL & Statistics**).
- Destructive `DELETE` actions on historical jobs, applications, or fetch logs.

---

## 3. Functional Requirements

1. **FR-15.1 (Strict Admin-Only Authorization)**:
   - Every `/manage/*` route uses `RoleRequiredMixin` (`allowed_roles = (User.AccountRole.ADMIN,)`); anonymous users redirect to login, and candidates/recruiters receive `403 Forbidden`.
2. **FR-15.2 (Composite-PK Rule Management & Reclassification)**:
   - Admins can create `RoleCategory` entries, add/assign weighted `Keyword` rules into `category_keywords` (`weight > 0`), remove obsolete mappings, and reclassify jobs safely using Feature 09's service.
3. **FR-15.3 (Non-Destructive Moderation)**:
   - User suspensions prevent login cleanly without deleting history; job status updates record `JobStatusHistory` entries; external sources toggle via `is_enabled`.
   - An admin cannot suspend their own currently logged-in admin account.

---

## 4. Database Tables Involved

*(No schema changes required — operates across existing domain tables: `users`, `recruiters`, `recruiter_employments`, `companies`, `jobs`, `internal_jobs`, `external_jobs`, `job_status_history`, `job_sources`, `fetch_logs`, `role_categories`, `keywords`, `category_keywords`, `job_categories`, `applications`.)*

---

## 5. URLs & Templates

- `config/urls.py`: `path("manage/", include("apps.core.admin_urls"))`
- Routes under `admin_panel` namespace (`admin_panel:dashboard`, `user_list`, `user_status_update`, `classification_manage`, `classification_rule_delete`, `reclassify_all`, `source_list`, `source_toggle`, `source_sync`, `fetch_log_list`, `job_list`, `job_status_update`).
- Templates under `templates/admin_panel/`:
  - `dashboard.html`
  - `user_list.html`
  - `classification_manage.html`
  - `source_list.html`
  - `fetch_log_list.html`
  - `job_list.html`

---

## 6. Testing Scenarios

1. Non-admin users (`CANDIDATE`, `RECRUITER`) get `403 Forbidden` across `/manage/*` routes; anonymous users redirect to login.
2. Admin suspends/reactivates a user account while self-suspension of logged-in admin is blocked cleanly.
3. Admin creates a `RoleCategory` + `Keyword` + `CategoryKeyword` weight, triggers reclassification, and deletes a mapping cleanly on MariaDB `CompositePrimaryKey`.
4. Admin creates a `JobSource`, toggles `is_enabled`, triggers a mocked `sync` inspecting `FetchLog`, and transitions a job status creating a `JobStatusHistory` entry.

---

## 7. Acceptance Criteria

- [ ] `/manage/` dashboard renders real-time counts and links cleanly to recruiter verification and company management.
- [ ] Admin can manage user statuses (with self-lockout protection), role categories/keyword weights, job sources, fetch logs, and job statuses.
- [ ] All admin actions respect non-destructive audit trails (`JobStatusHistory`, `FetchLog`).
- [ ] Strict `ADMIN`-only access enforced (`403` for non-admins).
- [ ] `docs/sql/15_admin_dashboard_queries.sql` documents platform summary and moderation SQL queries.
- [ ] All Feature 15 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Admin URL Prefix (`/manage/` vs. `/dashboard/admin/`)**:
   Using `/manage/` keeps routes clean and avoids colliding with Django's built-in `/admin/`. Does `/manage/` look good to you?
2. **Manual "Sync Now" Button on Job Sources**:
   Allowing an admin to trigger `sync_job_source(source)` for a single source on `/manage/sources/` runs synchronously (with a 15s `requests` timeout), while bulk 8-source sync runs via `fetch_external_jobs` cron. Does a single-source "Sync Now" button + link to Fetch Logs fit your workflow?
