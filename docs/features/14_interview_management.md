# Feature 14 — Interview Round Management & Feedback

- **Feature ID**: `14`
- **Status**: `AWAITING_APPROVAL`
- **Spec File**: `docs/features/14_interview_management.md`
- **Dependencies**: Feature 12 (`COMPLETED`)

---

## 1. Feature Objective

Enable verified recruiters to schedule sequential **interview rounds** (`round_number = 1, 2, ...`), attach meeting links, and record outcomes/feedback (`PENDING`, `PASSED`, `FAILED`, `ON_HOLD`) mapped to MariaDB `interview_rounds`, while giving candidates a read-only timeline of their scheduled rounds, meeting links, and recruiter feedback.

---

## 2. Scope

### In Scope
- `InterviewRound` model (`managed = False`, `db_table = "interview_rounds"`) in `apps/applications/models.py` + `apps/applications/migrations/0002_interview_round_model.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS interview_rounds` matching exact MariaDB DDL for `test_hiresphere`) + Django Admin registration.
- Forms in `apps/applications/forms.py`:
  - `InterviewRoundCreateForm`: `round_number` (positive integer, auto-populated to `max + 1`), optional `scheduled_at` (`datetime-local` HTML5 input), optional `meeting_link` (validated `http`/`https`, `max_length=1000`), optional `feedback`.
  - `InterviewRoundUpdateForm`: updates `scheduled_at`, `meeting_link`, `result` (`PENDING`, `PASSED`, `FAILED`, `ON_HOLD`), and `feedback`.
- **Recruiter Views (`VerifiedRecruiterMixin`, same verified company strictly enforced)**:
  - `GET/POST /applications/recruiter/<int:application_id>/interviews/` (`applications:recruiter_application_interviews`): View existing rounds for the application and schedule the next round (blocked on `WITHDRAWN` or `REJECTED` applications).
  - `GET/POST /applications/recruiter/interviews/<int:interview_id>/update/` (`applications:recruiter_interview_update`): Update round schedule, meeting link, `result`, and `feedback` inside `transaction.atomic()`.
- **Candidate Timeline View (`RoleRequiredMixin` `CANDIDATE`, owning candidate strictly enforced)**:
  - `GET /applications/my/<int:application_id>/interviews/` (`applications:candidate_application_interviews`): Shows candidate's scheduled interview rounds (`round_number`, `scheduled_at`, clickable `meeting_link`, `result` badge, and `feedback`).
- Linking `"Interviews (N)"` directly from `templates/applications/candidate_application_list.html` and `templates/applications/recruiter_job_applicants.html`.
- Explicit MariaDB SQL documentation in `docs/sql/14_interview_management_queries.sql`.

### Out of Scope
- Calendar `.ics` exports or email invites.
- Automatic `application_status` overwriting (recruiter retains explicit control over application status alongside round results, though we can show round progress cleanly on the applicant table).

---

## 3. Functional Requirements

1. **FR-14.1 (Sequential Round Uniqueness & Integrity)**:
   - `(application_id, round_number)` uniqueness (`uq_application_round`) prevents duplicate round numbers; `round_number >= 1` enforced in form & database.
   - Scheduling a new interview round is disallowed when `application_status` is `WITHDRAWN` or `REJECTED`.
2. **FR-14.2 (Strict Recruiter & Candidate Access Control)**:
   - Only verified recruiters affiliated with `application.job.company` can schedule or update interview rounds; other recruiters and candidates receive `403 Forbidden`.
   - Candidate interview timelines strictly verify `application.candidate == logged_in_candidate` (returning `404`/`403` for any other candidate).
3. **FR-14.3 (Safe URL Validation & Audit Preservation)**:
   - `meeting_link` validates `http`/`https` scheme only (blocking `javascript:` links).
   - Scheduled rounds are preserved alongside historical application attempts.

---

## 4. Database Tables & Schema Alignment

| Column | MariaDB Type | Constraints |
|---|---|---|
| `interview_id` | `bigint` PK AI | Primary key |
| `application_id` | `bigint` NOT NULL | `fk_interview_application -> applications(application_id)` |
| `round_number` | `int unsigned` NOT NULL | `UNIQUE uq_application_round (application_id, round_number)` |
| `result` | `enum('PENDING','PASSED','FAILED','ON_HOLD')` | Default `'PENDING'` |
| `scheduled_at` | `datetime` NULL | Optional |
| `feedback` | `text` NULL | Optional |
| `meeting_link` | `varchar(1000)` NULL | Optional (`http`/`https`) |

---

## 5. Testing Scenarios

1. Verified company recruiter schedules Round 1 (`PENDING`) and Round 2 for an active application; duplicate `round_number` is rejected gracefully.
2. Recruiter updates Round 1 `result` (`PASSED`) and `feedback` + `meeting_link` (unsafe `javascript:` `meeting_link` rejected).
3. Scheduling on a `WITHDRAWN` or `REJECTED` application is rejected.
4. Owning candidate sees rounds, meeting link, result, and feedback; another candidate cannot access the timeline (`404`/`403`).
5. Cross-company recruiter is blocked (`403 Forbidden`) from viewing/scheduling/updating rounds.

---

## 6. Acceptance Criteria

- [ ] `InterviewRound` maps cleanly to `interview_rounds` (`makemigrations --check --dry-run` passes).
- [ ] Verified company recruiters can schedule ordered rounds and update `result` / `feedback` / `meeting_link`.
- [ ] Ineligible applications (`WITHDRAWN`, `REJECTED`) cannot receive new rounds, and unsafe meeting URLs are blocked.
- [ ] Owning candidates can inspect their round timeline while unrelated candidates and cross-company recruiters are blocked.
- [ ] `docs/sql/14_interview_management_queries.sql` documents candidate schedules and pass-rate SQL queries.
- [ ] All Feature 14 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Auto-Updating `application_status` on Interview Scheduling / Round Result**:
   Should scheduling Round 1 while `application_status == 'APPLIED'` automatically move `application_status` to `'UNDER_REVIEW'` (or keep them independent)? *(We recommend keeping them independent—or moving `APPLIED -> UNDER_REVIEW` gently only when scheduling the first round; let us know your preference.)*
2. **Candidate Visibility of Feedback**:
   Roadmap states *"allow candidates to view their scheduled interview rounds and outcomes"*. Showing `feedback` on the candidate timeline is standard for transparency—confirming recruiters understand candidate-visible feedback? *(Yes, recommended.)*
