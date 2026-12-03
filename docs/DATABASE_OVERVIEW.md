# HireSphere Database Overview

## 1. Database Engine & Configuration

- **DBMS**: MariaDB `12.3.4-MariaDB` (local installation)
- **Database Name**: `hiresphere`
- **Storage Engine**: `InnoDB` across all 19 base tables
- **Charset / Collation**: `utf8mb4` / `utf8mb4_unicode_ci` (except `external_jobs.raw_payload`, which uses `utf8mb4_bin` with `CHECK (json_valid(raw_payload))`)
- **Django Backend**: `django.db.backends.mysql` using `mysqlclient` with `STRICT_TRANS_TABLES` SQL mode

---

## 2. Inspected 19-Table Schema Inventory

All 19 base tables were inspected read-only in Feature 01 (see [01_schema_inspection.sql](sql/01_schema_inspection.sql)). In Feature 02, `users.last_login` (`DATETIME NULL`) was added via an approved non-destructive migration and Django's internal system tables (`django_migrations`, `django_session`, `django_content_type`, `auth_permission`, `auth_group`, `auth_group_permissions`, `django_admin_log`) were initialized cleanly without creating `auth_user` or altering the remaining 18 business tables.

### A. Accounts & Companies

| Table | Primary Key | Key Columns & Constraints | Foreign Keys |
|---|---|---|---|
| `users` | `user_id` (`bigint`) | `email` (`UNIQUE`), `password_hash`, `last_login` (`datetime`, added in Feature 02), `account_role` (`ENUM('CANDIDATE','RECRUITER','ADMIN')`), `account_status` (`ENUM('ACTIVE','SUSPENDED','PENDING')`, default `'PENDING'`), `created_at` | — |
| `candidates` | `candidate_id` (`bigint`) | `user_id` (`UNIQUE`), `full_name`, `phone`, `location`, `resume_url`, `profile_summary` | `user_id -> users.user_id` |
| `recruiters` | `recruiter_id` (`bigint`) | `user_id` (`UNIQUE`), `linkedin_member_id` (`UNIQUE`), `linkedin_status` (`ENUM('NOT_CONNECTED','CONNECTED','FAILED')`), `approval_status` (`ENUM('PENDING','APPROVED','REJECTED')`), `linkedin_connected_at` | `user_id -> users.user_id` |
| `companies` | `company_id` (`bigint`) | `company_name`, `industry`, `location`, `website`, `company_status` (`ENUM('ACTIVE','INACTIVE')`), `created_at` | — |
| `recruiter_employments` | `employment_id` (`bigint`) | `UNIQUE (recruiter_id, company_id)`, `employer_name`, `verification_method` (`ENUM('LINKEDIN','MANUAL')`), `verification_status` (`ENUM('PENDING','VERIFIED','REJECTED')`), `verified_at`, `checked_at` | `recruiter_id -> recruiters.recruiter_id`, `company_id -> companies.company_id` |

### B. Job Management

| Table | Primary Key | Key Columns & Constraints | Foreign Keys |
|---|---|---|---|
| `jobs` | `job_id` (`bigint`) | `title` (`idx_job_title`), `description`, `location`, `job_type` (`ENUM('FULL_TIME','PART_TIME','CONTRACT','INTERNSHIP','REMOTE')`), `experience_level` (`ENUM('ENTRY_LEVEL','JUNIOR','MID_LEVEL','SENIOR','EXPERIENCED')`), `origin_type` (`ENUM('INTERNAL','EXTERNAL')`, `idx_job_origin`), `status` (`ENUM('ACTIVE','CLOSED','EXPIRED','INACTIVE')`, `idx_job_status`), `posted_at`, `expires_at`, `created_at`, `updated_at` | — |
| `internal_jobs` | `job_id` (`bigint`, 1:1 with `jobs`) | `closing_date`, `salary_min` (`decimal(12,2)`), `salary_max` (`decimal(12,2)`), indexes on `company_id` and `posted_by` | `job_id -> jobs.job_id`, `company_id -> companies.company_id`, `posted_by -> recruiters.recruiter_id` |
| `job_sources` | `source_id` (`bigint`) | `source_name` (`UNIQUE`), `source_type` (`ENUM('PUBLIC_API','PARTNER_API')`), `base_url`, `is_enabled` (`tinyint(1)`), `last_fetch_at`, `created_at` | — |
| `external_jobs` | `job_id` (`bigint`, 1:1 with `jobs`) | `UNIQUE (source_id, external_reference)`, `original_url`, `source_company_name`, `source_posted_at`, `fetched_at`, `last_seen_at`, `raw_payload` (`CHECK (json_valid(raw_payload))`) | `job_id -> jobs.job_id`, `source_id -> job_sources.source_id` |

### C. Candidate Activity

| Table | Primary Key | Key Columns & Constraints | Foreign Keys |
|---|---|---|---|
| `applications` | `application_id` (`bigint`) | `UNIQUE (candidate_id, job_id, attempt_number)`, `attempt_number` (`int unsigned`), `application_status` (`ENUM('APPLIED','UNDER_REVIEW','SHORTLISTED','REJECTED','ACCEPTED','WITHDRAWN')`), `applied_at`, `cover_letter`, indexes on `application_status` and `candidate_id` | `candidate_id -> candidates.candidate_id`, `job_id -> internal_jobs.job_id` |
| `interview_rounds` | `interview_id` (`bigint`) | `UNIQUE (application_id, round_number)`, `round_number` (`int unsigned`), `result` (`ENUM('PENDING','PASSED','FAILED','ON_HOLD')`), `scheduled_at`, `feedback`, `meeting_link` | `application_id -> applications.application_id` |
| `saved_jobs` | Composite PK `(candidate_id, job_id)` | `saved_at`, index `idx_saved_job` | `candidate_id -> candidates.candidate_id`, `job_id -> jobs.job_id` |

### D. Search Classification

| Table | Primary Key | Key Columns & Constraints | Foreign Keys |
|---|---|---|---|
| `role_categories` | `category_id` (`bigint`) | `category_name` (`UNIQUE`), `description` | — |
| `keywords` | `keyword_id` (`bigint`) | `keyword_text` (`UNIQUE`) | — |
| `category_keywords` | Composite PK `(category_id, keyword_id)` | `weight` (`decimal(5,2)`, default `1.00`), index `idx_ck_keyword` | `category_id -> role_categories.category_id`, `keyword_id -> keywords.keyword_id` |
| `job_keywords` | Composite PK `(job_id, keyword_id)` | `title_match_count` (`int unsigned`), `description_match_count` (`int unsigned`), index `idx_jk_keyword` | `job_id -> jobs.job_id`, `keyword_id -> keywords.keyword_id` |
| `job_categories` | Composite PK `(job_id, category_id)` | `match_score` (`decimal(10,2)`), `classified_at`, indexes `idx_jc_category`, `idx_jc_score` | `job_id -> jobs.job_id`, `category_id -> role_categories.category_id` |

### E. System Operations

| Table | Primary Key | Key Columns & Constraints | Foreign Keys |
|---|---|---|---|
| `fetch_logs` | `fetch_log_id` (`bigint`) | `started_at`, `completed_at`, `jobs_fetched`, `jobs_added`, `jobs_updated`, `fetch_status` (`ENUM('RUNNING','SUCCESS','PARTIAL_SUCCESS','FAILED')`), `error_summary`, indexes on `source_id`, `fetch_status`, `started_at` | `source_id -> job_sources.source_id` |
| `job_status_history` | `history_id` (`bigint`) | `old_status` (`ENUM` nullable), `new_status` (`ENUM` not null), `changed_at`, `change_reason`, indexes on `job_id`, `changed_at` | `job_id -> jobs.job_id` |

---

## 3. Django ORM Compatibility Findings (Pre-Feature 02)

Our read-only inspection revealed six concrete schema details that must be accounted for when writing Django ORM models:

1. **Custom Primary Key Column Names**:
   None of the 19 tables use Django's default `id` column (e.g., `user_id`, `job_id`, `application_id`). Every Django model mapped to an existing table must explicitly declare `primary_key=True` on its primary key field.
2. **Composite Primary Keys in 4 Junction Tables**:
   `saved_jobs`, `category_keywords`, `job_keywords`, and `job_categories` use composite primary keys `(col_a, col_b)`. Since we are running **Django 6.1.4**, these can be mapped using `models.CompositePrimaryKey(...)` alongside `managed = False`, or queried via explicit SQL where appropriate.
3. **`users` Table vs. Django `AbstractBaseUser` / `login()`**:
   The `users` table has `user_id`, `email`, `password_hash`, `account_role`, `account_status`, and `created_at`. It does **not** currently have:
   - a `password` column name (solved in Django by mapping `password = models.CharField(max_length=255, db_column='password_hash')` without altering the DB),
   - a `last_login` column (resolved in Feature 02 via approved Option B migration `accounts.0002_add_users_last_login` adding `last_login DATETIME NULL`),
   - an `is_superuser` column (handled via Python `@property` tied to `account_role == 'ADMIN'` and `account_status == 'ACTIVE'`).
4. **Django Internal Tables**:
   Initialized in Feature 02 after setting `AUTH_USER_MODEL = "accounts.User"`, so `django_admin_log.user_id` references `users.user_id` directly and no `auth_user` table was created.
5. **MariaDB `ENUM` Columns & `managed = False` Strategy**:
   All status/type columns use MariaDB `ENUM(...)`. In Django models, mapping these tables with `managed = False` and `CharField(choices=...)` (with `SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` in initial migrations for `test_hiresphere` compatibility) avoids destructive migration diffs while preserving MariaDB's database-level `ENUM` enforcement.
6. **Test Database Privileges**:
   Privileges on `test_hiresphere.*` were granted to `hiresphere_user@localhost`, enabling isolated MariaDB test runs without touching `hiresphere`.

---

## 4. Database Integration Safety Rules

1. **No Destructive Operations**: Never drop, recreate, truncate, or overwrite `hiresphere`.
2. **Explicit Approval for Schema Changes**: Any `ALTER TABLE` (such as adding `last_login` if chosen in Feature 02) must document why it is required, affected rows/tables, migration SQL, and rollback SQL before execution.
3. **Academic DBMS Demonstrations (`docs/sql/`)**: All explicit MariaDB SQL queries, joins, aggregates, subqueries, views, and transactions are documented in `docs/sql/`.
