# Feature 03 — Candidate Profile & Resume Management

- **Feature ID**: `03`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/03_candidate_profile.md`
- **Dependencies**: Feature 01 (`COMPLETED`), Feature 02 (`COMPLETED`)

---

## 1. Feature Objective

Allow authenticated **Candidates** to view and manage their profile information (`full_name`, `phone`, `location`, `profile_summary`) and either **upload a resume file** or **provide an external resume URL** stored safely in the existing `candidates` table—with strict file validation, secure resume download access, and candidate-only authorization.

---

## 2. Scope

### In Scope
- Expanding the `Candidate` model in `apps/accounts/models.py` (still `managed = False` against `candidates`) to map all existing columns: `phone`, `location`, `resume_url`, and `profile_summary` (no database `ALTER TABLE` required!).
- Candidate Profile View (`/accounts/candidate/profile/`) showing profile completeness, contact details, summary, and current resume status.
- Candidate Profile Edit View (`/accounts/candidate/profile/edit/`) allowing updates to profile fields and uploading/replacing/removing a resume file or external resume link.
- Authenticated Resume Download View (`/accounts/candidate/resume/` and `/accounts/candidate/<int:candidate_id>/resume/`) so local uploaded resumes in `media/resumes/` are served securely with access checks rather than exposed anonymously.
- Post-login convenience link in the navbar (`My Profile`) for `CANDIDATE` users, plus optional post-login redirect or prompt when a candidate has not yet completed their profile/resume.
- Explicit SQL verification queries in `docs/sql/03_candidate_profile_queries.sql`.

### Out of Scope
- Recruiter registration and profiles (Feature 04).
- Recruiter viewing candidate resumes inside job applications (Feature 12 — though our resume download helper will be cleanly structured so Feature 12 can grant access to recruiters reviewing an applicant).
- Parsing resume text or ML-based skill extraction (not requested; HireSphere uses rule-based classification).
- Adding extra tables such as `candidate_skills` or `education` (not in the existing 19-table schema).

---

## 3. Functional Requirements

1. **FR-3.1 (Candidate-Only Profile Access)**: Only authenticated users with `account_role == 'CANDIDATE'` may view or edit their candidate profile. `RECRUITER`, `ADMIN`, and anonymous users must be blocked (`302` to login for anonymous; `403` for non-candidates).
2. **FR-3.2 (Profile Management)**: Candidates can view and edit:
   - `full_name` (required, up to 150 chars)
   - `phone` (optional, up to 20 chars)
   - `location` (optional, up to 150 chars)
   - `profile_summary` (optional bio/skills/experience text)
3. **FR-3.3 (Dual Resume Support — File Upload or URL)**:
   - Candidates can **upload a resume file** (`.pdf`, `.doc`, or `.docx`, max `5 MB`) OR **provide a resume URL** (`http://` or `https://`).
   - Both options use the existing `candidates.resume_url` (`varchar(500)`) column cleanly without altering the database:
     - External URLs are stored as `https://...` / `http://...`.
     - Uploaded files are stored under `MEDIA_ROOT/resumes/<user_id>/<uuid>.<ext>` and their relative storage path (`resumes/<user_id>/<uuid>.<ext>`) is saved in `candidates.resume_url`.
4. **FR-3.4 (Resume Removal & Replacement)**:
   - Candidates can check `"Remove current resume"` to clear `resume_url` (and delete any old local file from `MEDIA_ROOT`).
   - Replacing a local uploaded resume with a new file or external URL safely deletes the previous local file after database save succeeds.
5. **FR-3.5 (Strict File & URL Validation)**:
   - Reject files exceeding `5 MB`.
   - Reject disallowed extensions and mismatched file signatures/magic bytes (e.g., an `.exe` or `.html` renamed to `.pdf`).
   - Reject non-HTTP(S) schemes (`javascript:`, `data:`, `file:`) for external URLs.
6. **FR-3.6 (Profile Completeness Indicator)**: Display a simple progress/completeness badge on the profile page (e.g., whether phone, location, summary, and resume are filled in) to encourage candidates to complete their profile before applying in Feature 12.

---

## 4. User Stories

- **As a candidate**, I want to update my full name, phone, location, and profile summary so recruiters know my background when I apply for jobs.
- **As a candidate**, I want to upload a PDF/DOCX resume or paste a link to my online resume so I can choose whichever format I prefer.
- **As a candidate**, I want my uploaded resume to be downloadable only by me (and later by recruiters I apply to) rather than publicly exposed to anyone guessing URLs.
- **As a recruiter or admin**, I should be blocked from accessing candidate profile editing endpoints (`/accounts/candidate/profile/`).

---

## 5. Expected User Interface

- **Navbar (`templates/base/_navbar.html`)**:
  - When logged in as `CANDIDATE`: show `My Profile` link pointing to `/accounts/candidate/profile/`.
- **Candidate Profile Page (`templates/accounts/candidate_profile.html`)**:
  - Header with candidate full name, account email, profile completeness badge (`e.g. 4 / 5 fields completed`), and `Edit Profile` button.
  - Card showing Contact & Location (`email`, `phone`, `location`), Profile Summary, and Resume section:
    - If local uploaded file: `"Uploaded Resume"` badge + `Download / View Resume` button.
    - If external URL: `"External Resume Link"` badge + `Open Resume Link` button (`target="_blank" rel="noopener noreferrer"`).
    - If none: helpful alert `"No resume provided yet. Add a resume before applying to internal jobs."`
- **Candidate Profile Edit Page (`templates/accounts/candidate_profile_edit.html`)**:
  - Bootstrap 5 form (`enctype="multipart/form-data"`) with fields for `full_name`, `phone`, `location`, `profile_summary`, `resume_file`, `resume_url`, and (if a resume is currently saved) a `"Remove current resume"` checkbox.
  - Clear inline validation errors and helper text (`Allowed formats: PDF, DOC, DOCX. Max size: 5 MB.`).

---

## 6. Backend Logic

1. **Model Expansion (`apps/accounts/models.py`)**:
   - Add `phone`, `location`, `resume_url`, and `profile_summary` to `Candidate` (`managed = False`, `db_table = "candidates"`).
   - Add helper properties on `Candidate`:
     - `has_resume`: returns `bool(self.resume_url)`
     - `is_external_resume`: returns `True` if `resume_url` starts with `http://` or `https://`
     - `is_uploaded_resume`: returns `True` if `resume_url` starts with `resumes/`
     - `completeness_percentage`: calculates percentage based on `full_name`, `phone`, `location`, `profile_summary`, `resume_url`.
   - Also update `apps/accounts/migrations/0001_initial.py` `state_operations`? Wait: since `Candidate` is `managed = False`, let's keep `state_operations` in `0001_initial.py` or add a clean state-only `0003_candidate_profile_fields.py` (`SeparateDatabaseAndState` with no DB SQL, since those columns ALREADY exist in `candidates`!) so `makemigrations --check --dry-run` continues to report `No changes detected`!
2. **Defensive Profile Lookup**:
   - Helper `get_or_create_candidate_profile(user)` using `Candidate.objects.get_or_create(user=user, defaults={"full_name": user.email.split("@")[0][:150]})` just in case a `CANDIDATE` user row was ever created manually outside registration.
3. **Secure File Storage & Validation (`apps/accounts/validators.py` or `forms.py`)**:
   - Validate file size `<= 5 * 1024 * 1024` bytes.
   - Validate extension in `{".pdf", ".doc", ".docx"}`.
   - Validate leading magic bytes of the uploaded file stream (and reset file pointer `.seek(0)` afterward):
     - `.pdf` -> starts with `b"%PDF-"`
     - `.docx` -> starts with `b"PK\x03\x04"` (ZIP container)
     - `.doc` -> starts with `b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"` (OLE compound doc)
   - Save using a generated UUID filename (`resumes/<user_id>/<uuid4().hex><ext>`) via `default_storage.save(...)` so original filenames never reach the filesystem.
   - Save old local path before update; once DB save succeeds (`transaction.atomic()`), delete the old local file cleanly if it was replaced or cleared.
4. **Protected Resume Download View**:
   - `CandidateResumeDownloadView` (`@role_required("CANDIDATE")` for own resume):
     - Verifies `candidate.is_uploaded_resume` and path normalization (`os.path.normpath` stays strictly under `resumes/`).
     - Opens file from `default_storage.open(...)` and returns `FileResponse` with `as_attachment=True`, safe filename (`resume_<candidate_id><ext>`), and `headers={"X-Content-Type-Options": "nosniff"}`.
     - Returns `404` if no local resume exists or the file is missing on disk.

---

## 7. Database Tables Involved

| Table | Role in Feature 03 | Schema Change Needed? |
|---|---|---|
| `candidates` | Stores `full_name`, `phone`, `location`, `resume_url`, `profile_summary` linked 1:1 to `users` | **No** (all columns already exist in `hiresphere`) |
| `users` | Provides authenticated user identity and `account_role == 'CANDIDATE'` check | **No** |

---

## 8. Relationships and Constraints

- `candidates.user_id` -> `users.user_id` (`1:1`, `UNIQUE`).
- `full_name`: `NOT NULL`, max length `150`.
- `phone`: nullable, max length `20`.
- `location`: nullable, max length `150`.
- `resume_url`: nullable, max length `500`.
- `profile_summary`: nullable `TEXT`.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/accounts/candidate/profile/` | `accounts:candidate_profile` | `CandidateProfileDetailView` | `CANDIDATE` only |
| `/accounts/candidate/profile/edit/` | `accounts:candidate_profile_edit` | `CandidateProfileUpdateView` | `CANDIDATE` only |
| `/accounts/candidate/resume/` | `accounts:candidate_resume_download` | `CandidateResumeDownloadView` | `CANDIDATE` only (own resume) |

---

## 10. Forms and Validation Rules

**`CandidateProfileForm`**:
- `full_name`: Required, stripped, `1..150` chars.
- `phone`: Optional, stripped, max `20` chars; if provided, must match `^[0-9+\-\s()]{7,20}$`.
- `location`: Optional, stripped, max `150` chars.
- `profile_summary`: Optional, stripped, max `5000` chars (reasonable UI guard for `TEXT`).
- `resume_file`: Optional `FileField` (`.pdf`, `.doc`, `.docx`; max `5 MB`; magic-byte checked).
- `resume_url`: Optional `URLField` (max `500` chars, `http`/`https` schemes only).
- `remove_resume`: Optional `BooleanField`.
- **Cross-field validation (`clean`)**:
  - Cannot upload `resume_file` AND enter a new `resume_url` at the same time (error: `"Please either upload a resume file or provide a resume URL, not both."`).
  - Cannot check `remove_resume` while simultaneously uploading a new `resume_file` or entering a new `resume_url`.
  - When rendering the edit form initially, if the stored `candidates.resume_url` is a local `resumes/...` path, do **not** prefill the `resume_url` URL input with the internal path (display `"Current uploaded file"` badge above the upload field instead).

---

## 11. Security Considerations

- **Role & Ownership Enforcement**: Views enforce `@role_required("CANDIDATE")` / `RoleRequiredMixin` (`allowed_roles=("CANDIDATE",)`), and always query `request.user.candidate_profile` (never accepting an unverified `candidate_id` from POST data).
- **Path Traversal Prevention**: Uploaded filenames are discarded and replaced with `uuid4().hex + ext`. Downloads verify the stored path starts with `resumes/` and contains no `..` traversal segments.
- **Content Spoofing Protection**: Magic-byte verification prevents disguised scripts/HTML/executables from being uploaded as PDFs/DOCX, and `X-Content-Type-Options: nosniff` + `Content-Disposition: attachment` prevent browser MIME sniffing.
- **XSS / Unsafe URL Schemes**: External resume URLs are restricted strictly to `http://` and `https://`, rendered using Django auto-escaping and `rel="noopener noreferrer"`.
- **CSRF Protection**: Profile edit form uses `{% csrf_token %}` on `POST`.
- **Media Directory Isolation**: Uploaded resumes inside `media/resumes/` remain excluded from Git via `.gitignore` (`media/*`, `!media/.gitkeep`).

---

## 12. Edge Cases

1. **Candidate Currently Has a Local File & Switches to External URL**: Old local file is deleted cleanly from disk after DB commit; `resume_url` becomes the external URL.
2. **Candidate Currently Has an External URL & Uploads a New File**: `resume_url` is overwritten with the new `resumes/<user_id>/<uuid>.<ext>` path.
3. **Candidate Edits Phone/Location Only Without Touching Resume Fields**: Existing `resume_url` (whether local file or external link) must remain preserved!
4. **Uploaded File Missing on Disk During Download**: If a file was deleted manually from `media/`, download view handles `FileNotFoundError` gracefully with a `404` / helpful flash message rather than a `500`.
5. **Invalid / Empty / Disguised PDF**: A text file renamed to `fake.pdf` fails magic-byte check (`%PDF-`) and is rejected before saving to disk.
6. **Non-Candidate Access**: A logged-in `RECRUITER` or `ADMIN` visiting `/accounts/candidate/profile/` receives `403 Forbidden`.

---

## 13. Dependencies

- Feature 01 (`templates/base/base.html`, `MEDIA_ROOT`, `MEDIA_URL`)
- Feature 02 (`apps.accounts.models.User`, `apps.accounts.models.Candidate`, `@role_required`, `RoleRequiredMixin`)

---

## 14. Testing Scenarios

1. **Authorization Tests**:
   - Anonymous user redirected to login (`302`) on profile, edit, and resume download URLs.
   - `RECRUITER` and `ADMIN` users receive `403` on `/accounts/candidate/profile/` and `/edit/`.
2. **Profile View & Update Tests**:
   - Candidate views profile (`200`), updates `full_name`, `phone`, `location`, `profile_summary`, and changes persist in MariaDB `candidates`.
   - Invalid phone number format is rejected with form error.
   - Updating text fields preserves an existing uploaded/linked resume.
3. **Resume Upload, Validation & Download Tests** (using isolated `override_settings(MEDIA_ROOT=tmp_dir)`):
   - Valid PDF upload (`b"%PDF-1.4..."`) saves under `resumes/<user_id>/...`, updates `candidates.resume_url`, and downloads via `/accounts/candidate/resume/` (`200`, `Content-Disposition: attachment`).
   - Disallowed extension (`.exe` / `.txt`) and fake PDF (`b"<html>..."` named `.pdf`) are rejected.
   - Oversized file (`> 5 MB`) is rejected.
   - Providing both `resume_file` and `resume_url` is rejected.
   - Valid `https://...` URL saves cleanly; `javascript:alert(1)` is rejected.
   - Checking `remove_resume` clears `candidates.resume_url` and deletes the local file from `MEDIA_ROOT`.

---

## 15. Acceptance Criteria

- [x] `Candidate` model maps all columns of `candidates` without modifying the MariaDB table schema (`makemigrations --check --dry-run` shows no pending changes).
- [x] Candidates can view and edit their profile, upload a validated resume file (`.pdf`/`.doc`/`.docx` <= 5 MB), or save an external HTTPS/HTTP resume link.
- [x] Local uploaded resumes download securely only for authorized access and are cleaned up on replacement/removal.
- [x] `RECRUITER`, `ADMIN`, and anonymous users cannot view or edit a candidate's profile.
- [x] `docs/sql/03_candidate_profile_queries.sql` documents explicit MariaDB SQL queries for candidate profile completeness and resume reporting.
- [x] All Feature 03 automated tests pass against MariaDB (`test_hiresphere`) using temporary isolated media storage.
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/accounts/migrations/0003_candidate_profile_fields.py` (state-only migration updating Django's unmanaged `Candidate` model state to include `phone`, `location`, `resume_url`, `profile_summary`)
- `apps/accounts/validators.py` (file extension, size, and magic-byte validation)
- `templates/accounts/candidate_profile.html`
- `templates/accounts/candidate_profile_edit.html`
- `docs/sql/03_candidate_profile_queries.sql`

### Modified
- `apps/accounts/models.py` (add `phone`, `location`, `resume_url`, `profile_summary` and helper properties to `Candidate`)
- `apps/accounts/forms.py` (add `CandidateProfileForm`)
- `apps/accounts/views.py` (add `CandidateProfileDetailView`, `CandidateProfileUpdateView`, `CandidateResumeDownloadView`)
- `apps/accounts/urls.py` (add candidate profile & resume routes)
- `apps/accounts/admin.py` (show `phone`, `location` in `CandidateAdmin`)
- `apps/accounts/tests.py` (add Feature 03 test suite)
- `templates/base/_navbar.html` (add `My Profile` link for `CANDIDATE` users)
- `docs/FEATURE_ROADMAP.md` (update Feature 03 status)

---

## Design Decisions & Questions for Review

1. **Using Existing `candidates.resume_url` for Both File Uploads and External Links (Zero Schema Change)**:
   Because `candidates` already has `resume_url VARCHAR(500)`, storing external URLs as `https://...` and uploaded files as `resumes/<user_id>/<uuid>.<ext>` lets us support both upload and URL modes cleanly with **no `ALTER TABLE`**. Do you approve this approach?
2. **Allowed Resume File Formats & Size Limit**:
   We propose allowing `.pdf`, `.doc`, and `.docx` up to **5 MB** with magic-byte content validation. Would you like to keep `.pdf`/`.doc`/`.docx` (5 MB) or restrict strictly to `.pdf` only?
3. **Profile URL Prefix (`/accounts/candidate/profile/`)**:
   Keeping `Candidate` profile views inside `apps.accounts` matches [ARCHITECTURE.md](file:///home/harshlangalia/Projects/HireSphere/docs/ARCHITECTURE.md) and avoids circular imports with `User`. Are you happy with `/accounts/candidate/profile/` (or would you prefer `/candidate/profile/`)?
