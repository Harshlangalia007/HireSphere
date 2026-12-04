# Feature 12 — Job Applications (Internal & External Redirect)

- **Feature ID**: `12`
- **Status**: `AWAITING_APPROVAL`
- **Spec File**: `docs/features/12_job_applications.md`
- **Dependencies**: Feature 03 (`COMPLETED`), Feature 07 (`COMPLETED`), Feature 10 (`AWAITING_APPROVAL`)

---

## 1. Feature Objective

Build the `applications` app enabling authenticated candidates (`CANDIDATE`) to submit tracked applications to **active internal jobs** (stored in MariaDB `applications`), redirect cleanly to `external_jobs.original_url` for **active external jobs** without creating invalid internal application rows, track their submitted applications, and allow verified recruiters to review applicants and update application statuses for their company's openings.

---

## 2. Scope

### In Scope
- New Django app `apps/applications/` (`models.py`, `forms.py`, `views.py`, `urls.py`, `admin.py`, `tests.py`, `migrations/0001_initial.py`), registered in `config/settings.py` and `config/urls.py` (`path("applications/", include("apps.applications.urls"))`).
- `Application` model (`managed = False`) mapped to `applications` (`application_id`, `candidate`, `job` FK -> `InternalJob` matching MariaDB `fk_application_job`, `attempt_number`, `application_status`, `applied_at`, `cover_letter`, `uq_candidate_job_attempt`), with `0001_initial.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS applications` for `test_hiresphere`).
- **Candidate Apply Flow**:
  - `GET/POST /applications/apply/<int:job_id>/` (`applications:apply_internal`): Validates active internal job (`status='ACTIVE'`, `expires_at` not passed), verifies candidate has not already submitted an active (non-`WITHDRAWN`) application, captures optional `cover_letter`, saves `attempt_number = 1`, `application_status = 'APPLIED'`.
  - `GET /applications/external/<int:job_id>/redirect/` (`applications:external_apply_redirect`): Validates active external job and `http`/`https` `original_url`, returning HTTP redirect (`302`) to the external ATS URL (returns `404`/`400` if job is `EXPIRED`).
- **Candidate Tracker**:
  - `GET /applications/my/` (`applications:candidate_application_list`): Lists all applications submitted by the logged-in candidate (`job.title`, `company`, `attempt_number`, `application_status`, `applied_at`).
- **Recruiter Applicant Management**:
  - `GET /applications/recruiter/job/<int:job_id>/` (`applications:recruiter_job_applicants`): Lists applicants for that company's internal job, displaying candidate details, cover letter, resume link/download, status, and filter by `application_status`.
  - `POST /applications/recruiter/<int:application_id>/status/` (`applications:recruiter_update_status`): Updates `application_status` (`APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`, `REJECTED`, `ACCEPTED`) transactionally; strictly blocks recruiters from forcing `WITHDRAWN` or altering already-withdrawn applications.
- **Applicant Resume Access (`apps/accounts/views.py`)**:
  - Extend `CandidateResumeDownloadView` so a verified recruiter whose active verified company owns an `InternalJob` that the candidate has applied to is authorized to download that candidate's resume PDF (`403` for unrelated candidates/companies).
- Replacing `"Apply Now (Coming in Feature 12)"` on `templates/jobs/job_detail.html` and adding `"My Applications"` to `_navbar.html`.
- Explicit MariaDB SQL documentation in `docs/sql/12_applications_queries.sql`.

### Out of Scope
- Candidate withdrawal and second-attempt reapplication (`attempt_number >= 2`) — **Feature 13**.
- Interview round scheduling & feedback (`interview_rounds`) — **Feature 14**.
- Email notifications / Celery background mailers.

---

## 3. Functional Requirements

1. **FR-12.1 (Schema-Level Internal vs External Separation)**:
   - MariaDB `applications.job_id` has a foreign key strictly referencing `internal_jobs(job_id)`.
   - Attempting to submit an internal application against an `EXTERNAL` job is blocked cleanly (`404` / redirect guidance); active external jobs exclusively direct candidates to `external_jobs.original_url`.
2. **FR-12.2 (Active Job & Duplicate Guards)**:
   - Applications are rejected when `job.status != 'ACTIVE'` or `job.expires_at <= now` (or `internal_detail.closing_date < today`).
   - Inside `transaction.atomic()`, check whether an application with `application_status != 'WITHDRAWN'` already exists for `(candidate, job)`. If found, prevent duplicate submission cleanly with a status message.
3. **FR-12.3 (Recruiter Authorization & Cross-Company Isolation)**:
   - Only active, approved recruiters (`VerifiedRecruiterMixin`) currently verified for the job's `company` (`get_verified_company(recruiter) == internal_job.company`) can view applicants or update application statuses for that job; any other recruiter, candidate, or unverified user receives `403 Forbidden`.
4. **FR-12.4 (Status Transition Rules)**:
   - Recruiter status form allows `APPLIED`, `UNDER_REVIEW`, `SHORTLISTED`, `REJECTED`, `ACCEPTED`.
   - Recruiters cannot set `WITHDRAWN` and cannot modify an application whose current status is `WITHDRAWN`.

---

## 4. Database Tables & Schema Notes

| Table | Purpose | Constraints |
|---|---|---|
| `applications` | Internal job applications & attempt tracking | `PK (application_id)`, `fk_application_candidate -> candidates(candidate_id)`, `fk_application_job -> internal_jobs(job_id)`, `UNIQUE uq_candidate_job_attempt (candidate_id, job_id, attempt_number)` |

---

## 5. URLs, Views, and Templates

- `apps/applications/urls.py`:
  - `apply/<int:job_id>/` -> `ApplyInternalJobView` (`applications:apply_internal`)
  - `external/<int:job_id>/redirect/` -> `ExternalApplyRedirectView` (`applications:external_apply_redirect`)
  - `my/` -> `CandidateApplicationListView` (`applications:candidate_application_list`)
  - `recruiter/job/<int:job_id>/` -> `RecruiterJobApplicantsView` (`applications:recruiter_job_applicants`)
  - `recruiter/<int:application_id>/status/` -> `RecruiterApplicationStatusUpdateView` (`applications:recruiter_update_status`)
- Templates under `templates/applications/`:
  - `apply_form.html`
  - `candidate_application_list.html`
  - `recruiter_job_applicants.html`
- Updated existing templates: `templates/jobs/job_detail.html`, `templates/jobs/recruiter_job_list.html` (add `"View Applicants (N)"` button per job), `templates/base/_navbar.html`.

---

## 6. Testing Scenarios

1. Candidate successfully applies to an active internal job -> `Application` row created with `attempt_number=1`, `application_status='APPLIED'`, visible in `/applications/my/`.
2. Duplicate active application to the same internal job is blocked without creating a second row.
3. Applying to `CLOSED`, `EXPIRED`, `INACTIVE`, past-closing-date internal jobs, or `EXTERNAL` jobs via internal apply URL is rejected.
4. Active external job redirect opens/redirects (`302`) to `original_url`; expired external job redirect is blocked.
5. Verified recruiter of the job's company can list applicants, download an applicant's resume, and update `application_status` (`APPLIED` -> `SHORTLISTED`); recruiter from another company or non-verified recruiter gets `403 Forbidden`.
6. Recruiter attempting to set status `WITHDRAWN` is rejected.

---

## 7. Acceptance Criteria

- [ ] `Application` model and `applications.0001_initial` align cleanly with MariaDB `applications` (`makemigrations --check --dry-run` passes).
- [ ] Candidates can apply to active internal jobs, view `/applications/my/`, and are safely blocked from duplicate active applications or non-active/external internal submissions.
- [ ] External jobs redirect cleanly to validated external URLs when `ACTIVE` and block apply when `EXPIRED`.
- [ ] Verified company recruiters can view applicants, access applicant resumes, and update valid application statuses while cross-company recruiters get `403`.
- [ ] `docs/sql/12_applications_queries.sql` documents explicit MariaDB queries for candidate tracking and recruiter pipeline counts.
- [ ] All Feature 12 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Resume Requirement Before Applying**:
   Should applying to an internal job **require** the candidate to already have a resume uploaded or linked on their profile (`candidate.has_resume`, redirecting to profile with a clear warning if missing), or allow applying without a resume while showing a prompt? *(We recommend requiring a profile resume so recruiters always have a resume to review, matching Section 5.E.)*
2. **Recruiter Access Scope (`Company` vs. `posted_by`)**:
   Roadmap Feature 12 states *"view applicants for their company's jobs"*. Should **any verified recruiter currently affiliated with that job's `company`** be allowed to review applicants and update statuses, or only the single recruiter who posted the job (`posted_by`)? *(We recommend allowing any verified recruiter currently verified at that `company`, since hiring teams collaborate across a company while blocking other companies with `403`.)*
3. **Recruiter Action When Application Reaches Terminal Status (`REJECTED` / `ACCEPTED`)**:
   Should recruiters still be allowed to adjust status after `REJECTED`/`ACCEPTED` (e.g. fixing a misclick), or should terminal statuses lock further edits? *(Default: allow changing among the 5 recruiter-managed statuses inside `transaction.atomic()` for flexibility, while strictly rejecting `WITHDRAWN`.)*
