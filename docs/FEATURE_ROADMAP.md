# HireSphere Master Feature Roadmap

This document defines the incremental, feature-by-feature development plan for **HireSphere** (Hybrid Job Portal & Job Aggregation System).

## Development Rules

1. **One Feature at a Time**: Features are built in dependency order. Unrelated features are not implemented in parallel.
2. **Specification Before Code**: Every feature must have an approved specification in `docs/features/` before any implementation code is written.
3. **Mandatory Approval Gate**: After a specification is written, development pauses for review and explicit approval from the project owner.
4. **Database Safety**: The existing `hiresphere` MariaDB schema is never dropped, truncated, or structurally altered without analysis, rollback planning, and explicit approval.

## Allowed Feature Statuses

- `PLANNED` — Listed in roadmap; specification not yet written.
- `DOCUMENTED` — Specification written in `docs/features/`.
- `AWAITING_APPROVAL` — Presented to the project owner for review.
- `APPROVED` — Specification approved; ready for implementation.
- `IN_PROGRESS` — Implementation underway.
- `TESTING` — Implementation complete; undergoing verification.
- `COMPLETED` — Tested, documented, and committed to Git.

---

## Feature Overview & Dependency Matrix

| # | Feature | Spec File | Dependencies | Status |
|---|---|---|---|---|
| 01 | Project Foundation & Database Alignment | `docs/features/01_project_foundation.md` | Initial Scaffold | `COMPLETED` |
| 02 | Authentication & Single-Role Access Control | `docs/features/02_authentication.md` | 01 | `COMPLETED` |
| 03 | Candidate Profile & Resume Management | `docs/features/03_candidate_profile.md` | 02 | `COMPLETED` |
| 04 | Recruiter Registration & Employment Submission | `docs/features/04_recruiter_registration.md` | 02 | `COMPLETED` |
| 05 | Company Management & Recruiter Associations | `docs/features/05_company_management.md` | 04 | `COMPLETED` |
| 06 | Recruiter Verification & LinkedIn Integration | `docs/features/06_recruiter_verification.md` | 04, 05 | `COMPLETED` |
| 07 | Internal Job Management & Status History | `docs/features/07_internal_job_management.md` | 05, 06 | `COMPLETED` |
| 08 | External Job Aggregation & Fetch Logging | `docs/features/08_external_job_aggregation.md` | 01, 07 | `COMPLETED` |
| 09 | Rule-Based Keyword Classification | `docs/features/09_keyword_classification.md` | 07, 08 | `COMPLETED` |
| 10 | Unified Job Search & Filtering | `docs/features/10_job_search_and_filtering.md` | 07, 08, 09 | `COMPLETED` |
| 11 | Saved Jobs (Bookmarks) | `docs/features/11_saved_jobs.md` | 03, 10 | `COMPLETED` |
| 12 | Job Applications (Internal & External Redirect) | `docs/features/12_job_applications.md` | 03, 07, 10 | `COMPLETED` |
| 13 | Application Withdrawal & Reapplication | `docs/features/13_application_withdrawal_and_reapplication.md` | 12 | `COMPLETED` |
| 14 | Interview Round Management & Feedback | `docs/features/14_interview_management.md` | 12 | `AWAITING_APPROVAL` |
| 15 | Admin Management Dashboard | `docs/features/15_admin_dashboard.md` | 02–14 | `AWAITING_APPROVAL` |
| 16 | DBMS Reporting, Explicit SQL & Statistics | `docs/features/16_reporting_and_statistics.md` | 15 | `PLANNED` |
| 17 | End-to-End Testing & Finalization | `docs/features/17_testing_and_finalization.md` | 01–16 | `PLANNED` |

> **Note on order**: Company Management (05) and Recruiter Registration (04) are ordered so recruiter registration can capture initial company details cleanly, followed by company management and verification (06) before recruiters can publish internal jobs (07). Keyword Classification (09) is placed before Unified Job Search (10) so category filtering has real classification data to query.

---

## Detailed Feature Breakdown

### Feature 01 — Project Foundation & Database Alignment
- **Description**: Inspect all 19 tables in the existing `hiresphere` MariaDB database, identify any incompatibilities between the SQL schema and Django ORM conventions, document schema alignment decisions, set up base Bootstrap 5 templates (`base.html`, navbar, messages, footer), and verify Django + MariaDB startup.
- **Dependencies**: Initial project scaffold (completed prior to Feature 01).
- **Expected Deliverables**:
  - Live schema inspection report and model-to-table mapping strategy (`managed = False` vs. controlled migrations).
  - Base Bootstrap 5 layout templates and static CSS/JS entry points.
  - Verified database connectivity and `manage.py check`.
- **Testing Requirements**: Database connection check, schema verification queries, base template rendering test.
- **Status**: `COMPLETED`

### Feature 02 — Authentication & Single-Role Access Control
- **Description**: User registration, login, logout, password hashing via Django auth, and strict single-role enforcement (`CANDIDATE`, `RECRUITER`, `ADMIN`) mapped to `users`.
- **Dependencies**: Feature 01.
- **Expected Deliverables**:
  - `accounts` app with authentication views, forms, role decorators/mixins, and Bootstrap 5 auth templates.
  - Enforcement that each user account holds exactly one role.
- **Testing Requirements**: Registration, login/logout, invalid credential rejection, role-based access denial tests, duplicate email/account checks.
- **Status**: `COMPLETED`

### Feature 03 — Candidate Profile & Resume Management
- **Description**: Allow candidates to create, view, and edit their profile and upload or link a resume with strict file type and size validation, mapped to `candidates`.
- **Dependencies**: Feature 02.
- **Expected Deliverables**:
  - Candidate profile form, view, template, and secure resume upload handling in `media/`.
- **Testing Requirements**: Profile creation/update, valid/invalid resume file upload rejection, candidate-only authorization check.
- **Status**: `COMPLETED`

### Feature 04 — Recruiter Registration & Employment Submission
- **Description**: Allow recruiters to register with company details and submit employment claims for verification, mapped to `recruiters` and `recruiter_employments`.
- **Dependencies**: Feature 02.
- **Expected Deliverables**:
  - Recruiter onboarding flow, employment claim form, and initial pending-verification state.
- **Testing Requirements**: Recruiter signup flow, employment record creation, preventing candidate access to recruiter onboarding.
- **Status**: `COMPLETED`

### Feature 05 — Company Management & Recruiter Associations
- **Description**: Manage company profiles and associate multiple recruiters with the same company while tracking employment status, mapped to `companies` and `recruiter_employments`.
- **Dependencies**: Feature 04.
- **Expected Deliverables**:
  - Company creation/selection, company detail pages, and multi-recruiter association logic.
- **Testing Requirements**: Multiple recruiters linked to one company, duplicate/invalid company constraints, authorization checks.
- **Status**: `COMPLETED`

### Feature 06 — Recruiter Verification & LinkedIn Integration
- **Description**: Connect recruiter LinkedIn accounts using actual supported LinkedIn OAuth/API scopes, inspect what fields are genuinely returned, and combine available identity evidence with an honest admin verification fallback (never faking employment verification).
- **Dependencies**: Features 04, 05.
- **Expected Deliverables**:
  - LinkedIn OAuth flow (or documented alternative if employment scopes are restricted), verification status transitions, and admin approval workflow.
- **Testing Requirements**: OAuth callback error handling, unverified recruiter restriction checks, approval state transition tests.
- **Status**: `COMPLETED`

### Feature 07 — Internal Job Management & Status History
- **Description**: Enable verified/approved recruiters to create, edit, close, and manage internal job postings strictly locked to their verified company (blocking unapproved recruiters and preventing company switching), recording every status transition in `job_status_history`.
- **Dependencies**: Features 05, 06.
- **Expected Deliverables**:
  - `jobs` app models/forms/views for internal job CRUD, verified-recruiter gate, locked verified-company assignment, and transactional status history logging.
- **Testing Requirements**: Unapproved recruiter blocked from posting, company locked to verified employment, job ownership enforcement, job status transition and history log tests.
- **Status**: `COMPLETED`

### Feature 08 — External Job Aggregation & Fetch Logging
- **Description**: Build periodic Django management commands using Python `requests` to fetch publicly available jobs from permitted APIs (e.g., Greenhouse, Lever, Ashby), normalize records into `jobs` and `external_jobs`, prevent duplicates via `(source, external_reference)`, track `fetch_logs`, and verify job absence across multiple consecutive fetches before marking expired (preserving expired records).
- **Dependencies**: Feature 01.
- **Expected Deliverables**:
  - Adapter modules per permitted source, `fetch_external_jobs` management command, multi-fetch expiry verification logic, and `fetch_logs` recording.
- **Testing Requirements**: Mocked API response parsing, deduplication tests, multi-fetch expiry threshold tests, error logging on API failure.
- **Status**: `COMPLETED`

### Feature 09 — Rule-Based Keyword Classification
- **Description**: Document and implement the rule-based classification engine using `role_categories`, `keywords`, `category_keywords`, `job_keywords`, and `job_categories` with the scoring formula `Score = 5T + 2K + C` and safeguards against generic keyword false positives.
- **Dependencies**: Features 07, 08.
- **Expected Deliverables**:
  - Classification service module, management command for batch/re-classification, and automatic classification hooks on job creation/import.
- **Testing Requirements**: Scoring formula unit tests (`5T + 2K + C`), generic keyword suppression tests, category ranking verification.
- **Status**: `COMPLETED`

### Feature 10 — Unified Job Search & Filtering
- **Description**: Provide candidates and visitors with a unified search interface covering both internal and external jobs, supporting filtering by category, location, job type, experience level, source type, and clear display of expired status.
- **Dependencies**: Features 07, 08, 09.
- **Expected Deliverables**:
  - Search & filter views, paginated Bootstrap 5 job listing templates, and job detail page.
- **Testing Requirements**: Combined internal/external query tests, multi-filter combinations, expired badge visibility, pagination tests.
- **Status**: `COMPLETED`

### Feature 11 — Saved Jobs (Bookmarks)
- **Description**: Allow candidates to bookmark/unbookmark both internal and external jobs, preserving saved records even if an external or internal job expires.
- **Dependencies**: Features 03, 10.
- **Expected Deliverables**:
  - Bookmark toggle endpoints/views, "Saved Jobs" dashboard page, mapped to `saved_jobs`.
- **Testing Requirements**: Duplicate bookmark prevention, unbookmarking, expired saved job retention test, candidate-only access.
- **Status**: `COMPLETED`

### Feature 12 — Job Applications (Internal & External Redirect)
- **Description**: Allow candidates to apply directly to active internal jobs (and redirect cleanly to original external URLs for external jobs). Enable recruiters to view applicants for their company's jobs and update application statuses.
- **Dependencies**: Features 03, 07, 10.
- **Expected Deliverables**:
  - `applications` app with apply flow, candidate application tracker, recruiter applicant management views, and status validation.
- **Testing Requirements**: Active internal job application, blocked application to expired/closed jobs, recruiter cross-company access denial.
- **Status**: `COMPLETED`

### Feature 13 — Application Withdrawal & Reapplication
- **Description**: Allow candidates to withdraw an active application and reapply to the same job afterward while preserving every attempt as a separate historical record (`Attempt 1: APPLIED -> WITHDRAWN`, `Attempt 2: APPLIED`) and blocking concurrent active attempts.
- **Dependencies**: Feature 12.
- **Expected Deliverables**:
  - Transactional withdrawal and reapplication logic, attempt numbering/history UI, and database-level/application-level active-attempt guards.
- **Testing Requirements**: Withdraw transitions, reapplication creating a second row without overwriting the first, blocking duplicate active applications.
- **Status**: `COMPLETED`

### Feature 14 — Interview Round Management & Feedback
- **Description**: Allow recruiters to schedule interview rounds for active applications and record feedback; allow candidates to view their scheduled interview rounds and outcomes.
- **Dependencies**: Feature 12.
- **Expected Deliverables**:
  - Interview round scheduling forms, recruiter feedback views, candidate interview timeline, mapped to `interview_rounds`.
- **Testing Requirements**: Round ordering/scheduling validation, feedback updates, candidate visibility restricted to own applications.
- **Status**: `AWAITING_APPROVAL`

### Feature 15 — Admin Management Dashboard
- **Description**: Custom admin views (complementing Django Admin) for managing users and account statuses, approving recruiters, managing companies, role categories, keywords/mappings, external job sources, fetch logs, and expired jobs.
- **Dependencies**: Features 02–14.
- **Expected Deliverables**:
  - Admin-only dashboard routes, moderation tables, and category/keyword/source management forms.
- **Testing Requirements**: Admin-only authorization, recruiter approval/rejection actions, keyword mapping CRUD, fetch log inspection.
- **Status**: `AWAITING_APPROVAL`

### Feature 16 — DBMS Reporting, Explicit SQL & Statistics
- **Description**: Implement system statistics dashboards and curate documented MariaDB-compatible explicit SQL queries in `docs/sql/` demonstrating joins, aggregates, subqueries, database views, indexes, and transactions for academic DBMS evaluation.
- **Dependencies**: Feature 15.
- **Expected Deliverables**:
  - `docs/sql/` query suite with explanations and execution notes; statistics view backed by explicit SQL queries.
- **Testing Requirements**: SQL query execution against MariaDB, verification of view definitions, accurate aggregate counts.
- **Status**: `PLANNED`

### Feature 17 — End-to-End Testing & Finalization
- **Description**: Comprehensive integration testing across all user roles, security audit (CSRF, SQLi, file upload, authorization), documentation completeness check, and college evaluation preparation.
- **Dependencies**: Features 01–16.
- **Expected Deliverables**:
  - Automated test suite report, updated documentation, clean README and evaluation guide.
- **Testing Requirements**: Full test suite pass with MariaDB, manual walkthrough of every user journey.
- **Status**: `PLANNED`
