# Feature 01 — Project Foundation & Database Alignment

- **Feature ID**: `01`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/01_project_foundation.md`
- **Dependencies**: Initial Project Scaffold (completed)

---

## 1. Feature Objective

Establish a verified, working foundation between Django and the existing `hiresphere` MariaDB database without altering or risking existing schema or records, and set up the shared Bootstrap 5 base templates, static assets, and a minimal landing/health-check view so all subsequent features build on a reliable base.

---

## 2. Scope

### In Scope
- Fixing and verifying the local `.env` / MariaDB connection configuration (`DB_NAME=hiresphere`, credentials, character set, strict SQL mode).
- Performing a **read-only inspection** of all 19 existing tables in the `hiresphere` MariaDB database (`SHOW TABLES`, `SHOW CREATE TABLE`, `INFORMATION_SCHEMA` constraints, indexes, foreign keys, and row counts).
- Identifying and documenting any incompatibilities between the existing SQL schema and Django ORM / Django Auth (e.g., primary keys, `users` table structure vs. `AbstractBaseUser`, `ENUM` / `CHECK` columns, timestamp defaults, and Django internal tables like `django_migrations` / `django_session`).
- Proposing and documenting the exact ORM integration strategy (`managed = False` vs. controlled initial migration) before any model code or `migrate` command is run.
- Creating a lightweight `apps.core` app (or project-level `core` views) providing only:
  - Shared Bootstrap 5 base layout (`templates/base/base.html`) and partials (navbar, alerts/messages, footer).
  - Base stylesheet (`static/css/main.css`) and base vanilla JavaScript (`static/js/main.js`).
  - Minimal public home page (`/`) and safe database health-check endpoint/command (no credentials exposed).
- Standardizing the virtual environment setup (`.venv/` vs. empty `venv/`).

### Out of Scope
- User registration, login, logout, or role-based access control (Feature 02).
- Creating ORM models for all 19 tables at once (each domain's models are introduced/verified cleanly with its feature, after we complete the schema inspection report in this feature).
- Running destructive migrations or altering existing `hiresphere` tables without separate explicit approval.
- Dashboards, job listings, applications, or external API fetching.

---

## 3. Functional Requirements

1. **FR-1.1 (Database Connectivity)**: Django must connect cleanly to the existing `hiresphere` MariaDB database using `mysqlclient`, passing `python manage.py check` with zero errors.
2. **FR-1.2 (Read-Only Schema Audit)**: The system/developer must inspect and document every existing table, column type, nullability, default, primary key, unique key, foreign key, check constraint, and index in `hiresphere` in `docs/DATABASE_OVERVIEW.md` (and/or `docs/sql/01_schema_inspection.sql`).
3. **FR-1.3 (ORM Compatibility Analysis)**: Document how Django's built-in tables (`django_session`, `django_migrations`, `django_content_type`, `auth_permission`, `django_admin_log`) and custom `users` table will coexist with the existing 19 tables, identifying any required adjustments prior to Feature 02.
4. **FR-1.4 (Shared Base UI)**: Provide a responsive Bootstrap 5 base template (`base.html`) with:
   - Top navigation bar (brand link, placeholder links that become active in later features).
   - Flash message banner rendering Django `messages` (`success`, `info`, `warning`, `error`/`danger`).
   - Consistent footer and block structure (`{% block title %}`, `{% block extra_css %}`, `{% block content %}`, `{% block extra_js %}`).
5. **FR-1.5 (Landing Page)**: Provide a clean `/` landing page introducing HireSphere (Internal Portal + External Job Aggregator overview) using the Bootstrap 5 base layout.
6. **FR-1.6 (DB Verification Check)**: Provide a safe read-only verification (via Django check / management check) confirming MariaDB version, `hiresphere` database selection, and table count without printing sensitive credentials.

---

## 4. User Stories

- **As a developer/student**, I want Django connected to the existing `hiresphere` MariaDB database and all 19 tables documented so that I understand every constraint before writing ORM models.
- **As a developer/student**, I want a shared Bootstrap 5 base template and static setup so that every feature we build next shares a consistent, responsive design.
- **As an evaluator/visitor**, I want to open the root URL (`/`) and see a clean HireSphere home page confirming the application is running properly.

---

## 5. Expected User Interface

- **Base Layout (`templates/base/base.html`)**:
  - Bootstrap 5.3 CSS & JS bundle (via CDN or local static vendor file — see Unresolved Questions).
  - Clean responsive navbar with `HireSphere` brand logo/text and placeholder navigation links (`Browse Jobs`, `Login`, `Register` — inactive or routing to `/` until Feature 02/10).
  - Dismissible Bootstrap alert container for Django `messages`.
  - Main content container (`container py-4`).
  - Simple footer showing project title (`HireSphere — Hybrid Job Portal & Job Aggregation System`).
- **Home Page (`templates/core/home.html`)**:
  - Hero banner summarizing HireSphere's two pillars (Internal Recruitment Portal + External Job Aggregation).
  - Two/three Bootstrap cards explaining Candidate, Recruiter, and Aggregator capabilities.

---

## 6. Backend Logic

1. **Schema Inspection Workflow (Executed first during implementation)**:
   - Run read-only SQL queries via Django's `connection.cursor()` / `mariadb` client:
     - `SHOW FULL TABLES;`
     - `SHOW CREATE TABLE <table_name>;` for all 19 tables
     - `SELECT` queries on `INFORMATION_SCHEMA.TABLE_CONSTRAINTS` and `INFORMATION_SCHEMA.KEY_COLUMN_USAGE` for `hiresphere`
     - `SELECT` row counts per table (to verify whether seed/existing data exists and must be preserved).
   - Record findings in `docs/DATABASE_OVERVIEW.md` and save the inspection queries in `docs/sql/01_schema_inspection.sql`.
2. **Compatibility Assessment**:
   - Check `users` table columns (e.g., `id`, `email`, `password` / `password_hash`, `role`, `is_active`, `created_at`, etc.) against Django's `AbstractBaseUser` requirements (`last_login`, `is_active`, `is_staff`, `is_superuser`, `password` max length).
   - Check whether `django_migrations`, `django_session`, `auth_permission`, `django_content_type`, `django_admin_log` already exist in `hiresphere` or need to be created safely via `migrate`.
   - Present any required schema decisions before Feature 02 begins.
3. **Core App (`apps.core`)**:
   - Minimal `HomeView` (Django `TemplateView` or simple function-based view) rendering `core/home.html`.
   - Simple custom error templates (`404.html`, `500.html`) optional or standard minimal handling.

---

## 7. Database Tables Involved

Feature 01 performs **read-only inspection** across all 19 existing `hiresphere` tables:

- **Accounts & Companies**: `users`, `candidates`, `recruiters`, `companies`, `recruiter_employments`
- **Job Management**: `jobs`, `internal_jobs`, `job_sources`, `external_jobs`
- **Candidate Activity**: `applications`, `interview_rounds`, `saved_jobs`
- **Search Classification**: `role_categories`, `keywords`, `category_keywords`, `job_keywords`, `job_categories`
- **System Operations**: `fetch_logs`, `job_status_history`

No business tables are created, altered, truncated, or dropped in Feature 01.

---

## 8. Relationships and Constraints

- Existing primary keys, foreign keys, `UNIQUE` constraints, `CHECK` constraints, `ENUM` definitions, and indexes will be extracted directly from `hiresphere` during the Feature 01 inspection step and documented in `docs/DATABASE_OVERVIEW.md`.
- Any constraint differences that impact Django ORM (e.g., composite primary keys if any exist in junction tables like `category_keywords` or `job_keywords`, `ON DELETE CASCADE` vs. Django `on_delete`, or `CHECK` constraints in MariaDB) will be explicitly flagged before Feature 02.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Purpose |
|---|---|---|---|
| `/` | `core:home` | `HomeView` / `home` | Public HireSphere landing page using Bootstrap 5 base template |
| `/admin/` | `admin:index` | Django Admin | Built-in admin route (already wired in `config/urls.py`) |

---

## 10. Forms and Validation Rules

- None in Feature 01 (no user input forms are created at this stage).

---

## 11. Security Considerations

- **Secret Protection**: `.env` must never be read into documentation, logs, templates, or Git commits. Verify `.env` remains ignored by Git (`git status`).
- **Debug & Secret Key**: Ensure `DJANGO_SECRET_KEY` is loaded from `.env` and `DEBUG=False` safely fails if `DJANGO_SECRET_KEY` is missing.
- **Database Principle of Least Privilege**: Verify the configured `DB_USER` has access strictly to the `hiresphere` database (and check why `Access denied for user 'hiresphere_user'@'localhost' to database 'HireSphere'` occurred — note Linux MariaDB database names are case-sensitive: `hiresphere` vs. `HireSphere`).
- **No Exposed Diagnostics**: The public `/` page must never display database errors, table schemas, environment variables, or stack traces.
- **CSRF & Security Middleware**: Keep `CsrfViewMiddleware`, `XFrameOptionsMiddleware`, and `SecurityMiddleware` active in `config/settings.py`.

---

## 12. Edge Cases

1. **Case-Sensitive Database Name on Linux**: In `.env`, `DB_NAME` must be `hiresphere` (lowercase) rather than `HireSphere`, because MariaDB on Linux maps database names to case-sensitive filesystem directories.
2. **Multiple Virtual Environments**: Both `venv/` (empty, created during initial scaffold) and `.venv/` (populated with installed packages) currently exist in the project root. Feature 01 should standardize on one (`.venv/` or `venv/`) and remove the unused empty folder to prevent confusion.
3. **Django System Tables vs. Existing Schema**: Running `python manage.py migrate` before inspecting `hiresphere` could create `auth_user` alongside `users` or fail if tables conflict. Therefore, **no `migrate` command will be run** until after read-only inspection and explicit confirmation of the `AUTH_USER_MODEL` and migration strategy.
4. **Composite Keys / Non-Standard PKs**: If any junction table in `hiresphere` lacks a single-column `id` primary key, Django 6.x (`CompositePrimaryKey` or `managed = False` modeling) must be handled explicitly and documented.

---

## 13. Dependencies

- Initial project scaffold (`config/`, `manage.py`, `requirements.txt`, `.env.example`, `.gitignore`).
- User prerequisites:
  - `.env` configured with valid `DB_NAME=hiresphere` and `hiresphere_user` permissions on `hiresphere`.
  - Installed packages in the active virtual environment (`Django 6.1.4`, `mysqlclient 2.3.2`, `python-dotenv 1.2.4`, `requests 2.34.2`).

---

## 14. Testing Scenarios

1. **Django Configuration Check**: Run `.venv/bin/python manage.py check` and verify `System check identified no issues (0 silenced)` with successful MariaDB connection.
2. **Read-Only Schema Verification**: Query `SHOW FULL TABLES` in `hiresphere` and confirm all 19 expected tables are present and readable.
3. **Landing Page Test (`TestCase` / `Client`)**:
   - `GET /` returns HTTP `200 OK`.
   - Response uses `templates/core/home.html` extending `templates/base/base.html`.
   - Page contains expected HireSphere branding and Bootstrap 5 markup.
4. **Static Assets Check**: Verify `static/css/main.css` and `static/js/main.js` are served correctly in development (`DEBUG=True`).
5. **Security Check**: Confirm `.env` is ignored by `git status` and no secrets appear in rendered HTML or logs.

---

## 15. Acceptance Criteria

- [x] `python manage.py check` passes with zero errors against the `hiresphere` MariaDB database.
- [x] All 19 existing tables in `hiresphere` are inspected (read-only) and documented with columns, keys, constraints, and row counts in `docs/DATABASE_OVERVIEW.md` and `docs/sql/01_schema_inspection.sql`.
- [x] All incompatibilities (if any) between the existing SQL schema and Django ORM / `AUTH_USER_MODEL` are clearly documented with proposed solutions for Feature 02.
- [x] `templates/base/base.html` and `templates/core/home.html` render cleanly with Bootstrap 5 and static CSS/JS loaded.
- [x] Automated test(s) for Feature 01 pass (note: verify how Django test runner handles existing `hiresphere` DB without dropping it — e.g., `--keepdb` or separate test database grant check).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/core/__init__.py`
- `apps/core/apps.py`
- `apps/core/urls.py`
- `apps/core/views.py`
- `apps/core/tests.py`
- `templates/base/base.html`
- `templates/base/_navbar.html`
- `templates/base/_messages.html`
- `templates/base/_footer.html`
- `templates/core/home.html`
- `static/css/main.css`
- `static/js/main.js`
- `docs/sql/01_schema_inspection.sql`

### Modified
- `config/settings.py` (register `apps.core`)
- `config/urls.py` (include `apps.core.urls`)
- `docs/DATABASE_OVERVIEW.md` (add full inspected schema details & ORM compatibility notes)
- `docs/FEATURE_ROADMAP.md` (update Feature 01 status)
- `README.md` (update virtual environment path if standardized to `.venv/`)

---

## Design Decisions & Questions for Review

1. **Database Name Case in `.env`**: During our initial check, Django failed to connect with:
   `Access denied for user 'hiresphere_user'@'localhost' to database 'HireSphere'`.
   Because MariaDB database names on Linux are case-sensitive and your database is named `hiresphere` (lowercase), please check `DB_NAME=hiresphere` in your `.env` (and ensure `hiresphere_user` has privileges on `hiresphere.*`).
2. **Virtual Environment Standardization**: Both `venv/` (empty) and `.venv/` (where you installed all packages: Django `6.1.4`, `mysqlclient 2.3.2`, `python-dotenv 1.2.4`, `requests 2.34.2`) exist. **Recommendation**: Keep `.venv/` and delete the empty `venv/` folder (and update `README.md` to match). Do you agree?
3. **Bootstrap 5 Delivery (CDN vs. Local Vendor Files)**: Should we load Bootstrap 5 via official jsDelivr CDN links in `base.html` (simpler, standard) or download Bootstrap CSS/JS into `static/vendor/` so the app also works completely offline during college lab demos?
4. **Django Test Database Permission**: By default, Django's `manage.py test` creates and drops a temporary `test_hiresphere` database. Does `hiresphere_user` have privileges to create/drop `test_hiresphere` (never touching `hiresphere`), or should we verify/grant `test_hiresphere.*` during Feature 01?
