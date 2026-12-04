# Feature 11 — Saved Jobs (Bookmarks)

- **Feature ID**: `11`
- **Status**: `AWAITING_APPROVAL`
- **Spec File**: `docs/features/11_saved_jobs.md`
- **Dependencies**: Feature 03 (`COMPLETED`), Feature 10 (`AWAITING_APPROVAL`)

---

## 1. Feature Objective

Allow authenticated candidates (`CANDIDATE` role) to bookmark and unbookmark both **internal** and **external** jobs into `saved_jobs`, manage them from a dedicated **Saved Jobs** dashboard, and retain historical saved bookmarks seamlessly even when a job transitions to `EXPIRED`, `CLOSED`, or `INACTIVE`.

---

## 2. Scope

### In Scope
- Adding unmanaged `SavedJob` model (`managed = False`, `models.CompositePrimaryKey("candidate", "job")`) in `apps/jobs/models.py` mapped to MariaDB `saved_jobs`.
- Adding `apps/jobs/migrations/0004_saved_job_model.py` using `SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS saved_jobs` matching existing MariaDB DDL (`fk_saved_candidate`, `fk_saved_job` without cascade delete) for `test_hiresphere`.
- Candidate-only bookmark endpoints and dashboard:
  - `POST /jobs/<int:job_id>/save/` (`jobs:toggle_save_job`): Idempotently bookmark/unbookmark a job and redirect back safely (`next` validated as a local path).
  - `GET /jobs/saved/` (`jobs:saved_job_list`): Paginated dashboard listing all jobs saved by the logged-in candidate (ordered by `-saved_at`), clearly showing active vs `EXPIRED`/`CLOSED`/`INACTIVE` status badges.
- Activating the `"Save Job"` / `"Saved (Remove)"` toggle button on `templates/jobs/job_detail.html` (and bookmark state badge/button on `templates/jobs/job_list.html`) + adding `"Saved Jobs"` link in `_navbar.html` for `CANDIDATE` users.
- Explicit MariaDB SQL documentation in `docs/sql/11_saved_jobs_queries.sql`.

### Out of Scope
- Recruiter or Admin bookmarking (strictly `CANDIDATE` only).
- Organizing bookmarks into custom folders or sending expiry email alerts.

---

## 3. Functional Requirements

1. **FR-11.1 (Composite Primary Key & Duplicate Prevention)**:
   - `SavedJob` maps `(candidate_id, job_id)` as a `CompositePrimaryKey` matching MariaDB `PRIMARY KEY (candidate_id, job_id)`.
   - Repeated save attempts do not create duplicates or raise uncaught `IntegrityError`s.
2. **FR-11.2 (Role-Based Access Control)**:
   - Anonymous visitors clicking Save are redirected to login (`LOGIN_URL`); `RECRUITER` and `ADMIN` accounts receive `403 Forbidden`.
   - Each candidate can view and toggle only their own `saved_jobs` entries.
3. **FR-11.3 (Safe Status Rules & Expiry Retention)**:
   - Candidates can newly bookmark any `ACTIVE` job (internal or external).
   - Attempting to newly bookmark a non-active internal job (`CLOSED`/`INACTIVE`) or non-existent `job_id` returns `404` / clean feedback.
   - Candidates can **always remove** any existing bookmark—even if that job subsequently became `EXPIRED`, `CLOSED`, or `INACTIVE`.
   - Because jobs are marked `EXPIRED` rather than deleted, saved bookmarks remain preserved in `saved_jobs` and are displayed clearly with an `EXPIRED` warning badge on `/jobs/saved/`.

---

## 4. Database Tables & Schema Notes

| Table | Columns | Constraints |
|---|---|---|
| `saved_jobs` | `candidate_id`, `job_id`, `saved_at` | `PRIMARY KEY (candidate_id, job_id)`, `fk_saved_candidate -> candidates(candidate_id)`, `fk_saved_job -> jobs(job_id)` |

*(Note: Because `SavedJob` uses Django `CompositePrimaryKey`, Django 6.1 forbids direct `ModelAdmin` registration; `SavedJob` is accessed through the candidate UI and ORM/SQL.)*

---

## 5. URLs, Views, and Templates

- `POST /jobs/<int:job_id>/save/` (`ToggleSaveJobView`, `RoleRequiredMixin` `CANDIDATE`)
- `GET /jobs/saved/` (`SavedJobListView`, `RoleRequiredMixin` `CANDIDATE`)
- Updated templates:
  - `templates/jobs/saved_job_list.html`
  - `templates/jobs/job_detail.html` (replace `"Save Job (Coming in Feature 11)"` disabled button)
  - `templates/jobs/job_list.html` (show Saved indicator / quick toggle for logged-in candidates)
  - `templates/base/_navbar.html` (add `"Saved Jobs"` link under `user.is_candidate`)

---

## 6. Testing Scenarios

1. Candidate bookmarks an `ACTIVE` internal job and an `ACTIVE` external job -> rows created in `saved_jobs` and listed on `/jobs/saved/`.
2. Toggling save again removes the row cleanly (`SavedJob.DoesNotExist`).
3. Concurrent/duplicate `get_or_create` save attempt does not create duplicates or fail on PK constraint.
4. When a saved external job or internal job transitions to `EXPIRED` / `CLOSED`, `/jobs/saved/` preserves the record with its status badge, and the candidate can still unsave it.
5. Anonymous users, recruiters, and admins are denied access (`302` login / `403` forbidden).

---

## 7. Acceptance Criteria

- [ ] `SavedJob` maps cleanly to MariaDB `saved_jobs` (`makemigrations --check --dry-run` passes).
- [ ] Candidates can save/unbookmark internal and external jobs from `/jobs/` and `/jobs/<job_id>/` without duplicates.
- [ ] `/jobs/saved/` preserves expired/closed jobs with status badges and lets candidates unbookmark them.
- [ ] Non-candidates are strictly blocked (`403` / login redirect).
- [ ] `docs/sql/11_saved_jobs_queries.sql` documents MariaDB queries for candidate bookmarks and expired-saved joins.
- [ ] All Feature 11 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Bookmarking an Already-Expired External Job**:
   On `/jobs/<job_id>/` or `/jobs/` (with expired view enabled), should a candidate only be allowed to **newly** bookmark `ACTIVE` jobs (while keeping and removing existing bookmarks on expired jobs), or also newly bookmark `EXPIRED` external listings for reference? *(We recommend allowing new bookmarks on `ACTIVE` jobs only, while always preserving & allowing removal of already-saved expired jobs.)*
