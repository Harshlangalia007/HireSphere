# Feature 13 — Application Withdrawal & Reapplication

- **Feature ID**: `13`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/13_application_withdrawal_and_reapplication.md`
- **Dependencies**: Feature 12 (`COMPLETED`)

---

## 1. Feature Objective

Allow candidates to cleanly **withdraw** an active internal job application and **reapply** later to the same job—preserving every historical attempt (`Attempt 1: WITHDRAWN`, `Attempt 2: APPLIED`, etc.) as separate immutable-audit rows in `applications` while preventing concurrent active applications.

---

## 2. Scope

### In Scope
- Candidate withdrawal action (`POST /applications/<int:application_id>/withdraw/`, `applications:withdraw_application`):
  - Validates ownership (`application.candidate == logged_in_candidate`).
  - Uses `transaction.atomic()` + `select_for_update()` to confirm the application is currently in an active withdrawable state (`APPLIED`, `UNDER_REVIEW`, or `SHORTLISTED`).
  - Rejects withdrawal on already-`WITHDRAWN`, `REJECTED`, or `ACCEPTED` applications cleanly.
  - Updates `application_status = 'WITHDRAWN'` while preserving the row (`attempt_number = 1`, `applied_at`, `cover_letter`).
- Reapplication support on `ApplyInternalJobView` (`/applications/apply/<int:job_id>/`):
  - When a candidate's previous attempt(s) for that internal job are all `WITHDRAWN`, allow submitting a new application (`attempt_number = max_attempt + 1`, e.g., `#2`) with a fresh `cover_letter`, leaving prior `WITHDRAWN` rows completely untouched.
  - Continue strictly blocking duplicate **active** attempts (where any existing row has `application_status != 'WITHDRAWN'`).
- UI updates:
  - `templates/applications/candidate_application_list.html`: Show `"Withdraw"` button (with inline confirmation / POST form) on eligible active applications and clearly display attempt numbers (`#1`, `#2`, ...) across historical rows.
  - `templates/jobs/job_detail.html`: When all previous attempts are `WITHDRAWN`, display `"Reapply (Attempt #N)"` button + subtle note showing the prior withdrawn attempt.
  - `templates/applications/apply_form.html`: Show prior attempt summary (`e.g. Attempt #1 — Withdrawn`) when reapplying.
  - `templates/applications/recruiter_job_applicants.html`: Display attempt history cleanly so recruiters see both withdrawn prior attempts and active reapplications.
- Explicit MariaDB SQL documentation in `docs/sql/13_withdrawal_reapplication_queries.sql`.

### Out of Scope
- Deleting withdrawn rows (historical integrity requires keeping withdrawn attempts in MariaDB).
- Reapplying after recruiter `REJECTED` or `ACCEPTED` (only `WITHDRAWN` attempts reopen eligibility for reapplication).

---

## 3. Functional Requirements

1. **FR-13.1 (Transactional Withdrawal Guard)**:
   - Only the owning `CANDIDATE` can withdraw an application.
   - Withdrawal is strictly rejected unless current `application_status` is in `{'APPLIED', 'UNDER_REVIEW', 'SHORTLISTED'}`.
2. **FR-13.2 (Append-New-Attempt Reapplication)**:
   - Reapplying never overwrites or updates an existing `WITHDRAWN` row; it inserts a new `Application` row incrementing `attempt_number` (`uq_candidate_job_attempt (candidate_id, job_id, attempt_number)`).
   - Inside `transaction.atomic()`, `select_for_update()` locks existing `(candidate, job)` rows to prevent concurrent duplicate active rows.
3. **FR-13.3 (Blocked Reapplication After Recruiter Rejection / Active Application)**:
   - If a candidate already has an active attempt (`APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`) OR a final recruiter decision (`REJECTED`, `ACCEPTED`), submitting another application to that same job is blocked (`application_status != 'WITHDRAWN'` covers all non-withdrawn attempts!).

---

## 4. Database Tables Used

*(No schema changes required — uses existing `applications` columns and `uq_candidate_job_attempt`.)*

---

## 5. Testing Scenarios

1. Candidate withdraws `APPLIED` (or `UNDER_REVIEW` / `SHORTLISTED`) attempt #1 -> `application_status` becomes `'WITHDRAWN'`, row preserved.
2. Candidate then reapplies to the same open job -> creates second `Application` row (`attempt_number = 2`, `application_status = 'APPLIED'`), while attempt #1 remains `'WITHDRAWN'`.
3. Concurrent/duplicate active application while attempt #2 is active is blocked (`count == 2`).
4. Candidate cannot withdraw an already-`WITHDRAWN`, `REJECTED`, or `ACCEPTED` application, nor another candidate's application (`404`/`403`).
5. Recruiter cannot withdraw a candidate's application; candidate cannot reapply after `REJECTED`.

---

## 6. Acceptance Criteria

- [x] Candidates can withdraw active applications (`APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`) cleanly inside a transaction without deleting rows.
- [x] Reapplying creates `attempt_number = 2+` while preserving prior `WITHDRAWN` attempts intact.
- [x] Duplicate active applications and reapplication after `REJECTED`/`ACCEPTED` are strictly blocked.
- [x] Attempt history (`#1`, `#2`) is visible in candidate tracker, job detail, and recruiter applicant views.
- [x] `docs/sql/13_withdrawal_reapplication_queries.sql` documents attempt-history and withdrawal-rate SQL queries.
- [x] All Feature 13 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Cooldown or Max Reapplication Limit**:
   Currently a candidate who withdraws can reapply cleanly (`attempt_number = max + 1`). Should there be an optional cap like `MAX_APPLICATION_ATTEMPTS_PER_JOB = 3` (to prevent spam) or leave attempts uncapped as long as only 1 is active at a time? *(We recommend `MAX_APPLICATION_ATTEMPTS_PER_JOB = 3` or uncapped — either is a single constant; let us know your preference!)*
2. **Withdrawing When Status Is `ACCEPTED` or `REJECTED`**:
   Confirming: withdrawal is allowed only for in-progress statuses (`APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`), and blocked once `REJECTED`, `ACCEPTED`, or already `WITHDRAWN`. Does that look right?
