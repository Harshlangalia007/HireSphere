# HireSphere Database Overview

## 1. Database Engine & Configuration

- **DBMS**: MariaDB (local installation)
- **Database Name**: `hiresphere`
- **Storage Engine**: InnoDB (supports ACID transactions, row-level locking, and foreign key constraints)
- **Django Backend**: `django.db.backends.mysql` using the `mysqlclient` C driver with `utf8mb4` character set and `STRICT_TRANS_TABLES` SQL mode.

---

## 2. Existing 19-Table Schema Inventory

The `hiresphere` database already exists and contains 19 relational tables organized into five logical groups:

### A. Accounts & Companies
1. `users` — Core user accounts and authentication/role identity (`CANDIDATE`, `RECRUITER`, `ADMIN`).
2. `candidates` — Candidate profile details and resume metadata.
3. `recruiters` — Recruiter profile and verification state.
4. `companies` — Registered companies and organizational details.
5. `recruiter_employments` — Links recruiters to companies and tracks employment verification claims.

### B. Job Management
6. `jobs` — Shared/base job records (internal and external).
7. `internal_jobs` — Details specific to jobs posted directly by verified recruiters.
8. `job_sources` — Permitted external job board sources (e.g., Greenhouse, Lever, Ashby).
9. `external_jobs` — Normalized external job metadata, source reference IDs, and original apply URLs.

### C. Candidate Activity
10. `applications` — Candidate applications to internal jobs, preserving each application/reapplication attempt separately.
11. `interview_rounds` — Scheduled interview rounds and feedback linked to applications.
12. `saved_jobs` — Candidate bookmarks for both internal and external jobs.

### D. Search Classification
13. `role_categories` — Standardized job role categories.
14. `keywords` — Classification keywords.
15. `category_keywords` — Mapping between categories and keywords with weights.
16. `job_keywords` — Matched keywords per job (title vs. description matches).
17. `job_categories` — Computed classification scores (`Score = 5T + 2K + C`) linking jobs to categories.

### E. System Operations
18. `fetch_logs` — Audit logs and error tracking for periodic external job fetches.
19. `job_status_history` — Historical log of job lifecycle status transitions (active, closed, expired, etc.).

---

## 3. Database Integration Safety Rules

Because `hiresphere` already exists:

1. **No Destructive Operations**: Never drop, recreate, truncate, or overwrite the existing database.
2. **Inspect Before Modeling**: Before writing Django ORM models in Feature 01, we will inspect the exact table definitions (`SHOW CREATE TABLE` / `DESCRIBE`) of all 19 tables using read-only queries.
3. **Compatibility Check**: Any differences between existing SQL columns/keys and Django's ORM expectations (such as primary key naming, `auth_user` integration vs. custom `users` table, timestamps, or enum/check constraints) will be documented and explained before choosing `managed = False` or safe incremental `ALTER` migrations.
4. **Explicit Approval for Schema Changes**: If any structural change is required, we will document why it is needed, what data/tables it affects, migration steps, and rollback steps, and obtain approval before executing it.

---

## 4. Academic DBMS Demonstrations (`docs/sql/`)

As a BE ICT DBMS project, HireSphere intentionally pairs Django ORM usage with explicit, documented MariaDB SQL scripts stored in `docs/sql/`. These will demonstrate:

- **Schema & Integrity**: Primary keys, foreign keys (`ON DELETE` / `ON UPDATE` behavior), `UNIQUE` constraints (e.g., preventing duplicate external jobs per source or duplicate bookmarks), `CHECK` constraints, and normalization.
- **Cardinality**: One-to-One (`1:1`), One-to-Many (`1:N`), and Many-to-Many (`M:N`) relationships.
- **Query Techniques**: Multi-table `INNER` / `LEFT` joins, aggregate queries (`COUNT`, `AVG`, `GROUP BY`, `HAVING`), correlated and non-correlated subqueries, and SQL `VIEW`s.
- **Performance & Concurrency**: Strategic indexes on search/filter/foreign-key columns and explicit `START TRANSACTION` / `COMMIT` / `ROLLBACK` demonstrations.
