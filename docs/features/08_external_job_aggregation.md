# Feature 08 — External Job Aggregation & Fetch Logging

- **Feature ID**: `08`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/08_external_job_aggregation.md`
- **Dependencies**: Feature 01 (`COMPLETED`), Feature 07 (`COMPLETED`)

---

## 1. Feature Objective

Build a reliable, terms-compliant **External Job Aggregation Engine** using Python `requests` and Django management commands (ready for `cron`) to fetch publicly available job postings from permitted ATS APIs (**Greenhouse**, **Lever**, and **Ashby**), normalize them into `jobs` + `external_jobs`, prevent duplicates per source without cross-source title merging, verify job absence across multiple consecutive fetches before marking expired, preserve expired listings, and log every run in `fetch_logs`.

---

## 2. Scope

### In Scope
- Adding `JobSource` (`job_sources`), `ExternalJob` (`external_jobs`), and `FetchLog` (`fetch_logs`) models in `apps/jobs/models.py` (`managed = False` + `0002_external_aggregation_models.py` using `SeparateDatabaseAndState` and `CREATE TABLE IF NOT EXISTS` for `test_hiresphere`).
- Permitted public API adapter layer (`apps/jobs/aggregators/`):
  - `GreenhouseAdapter` (`boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true`)
  - `LeverAdapter` (`api.lever.co/v0/postings/{site}?mode=json`)
  - `AshbyAdapter` (`api.ashbyhq.com/posting-api/job-board/{board}`)
  - HTML-to-clean-text helper (`html.unescape` + tag stripping) for clean job descriptions while storing original JSON in `external_jobs.raw_payload`.
- Aggregation service (`apps/jobs/services/aggregation.py`):
  - Creates a `FetchLog` (`RUNNING` -> `SUCCESS` / `PARTIAL_SUCCESS` / `FAILED`).
  - Deduplicates strictly via `(source_id, external_reference)` (`uq_source_external_reference`)—never merging across different sources by title.
  - Updates `last_seen_at` on seen jobs, refreshes changed metadata, and restores `EXPIRED -> ACTIVE` if a previously expired job reappears in the source API (logging to `job_status_history`).
  - **Multi-Fetch Expiry Verification**: Only marks an `ACTIVE` external job `EXPIRED` after it has been absent across `N` consecutive successful fetches (default `2`, configurable via `EXTERNAL_EXPIRY_MISSING_FETCHES` in `settings.py`).
- Django management command `python manage.py fetch_external_jobs` (`--source`, `--dry-run`) suitable for periodic `cron` execution.
- Updating `JobDetailView` (`/jobs/<int:job_id>/`) and `templates/jobs/job_detail.html` to display external jobs (source name, source company name, `"Apply on External Site"` button for `ACTIVE` jobs, and clear `"EXPIRED"` notice preserving expired listings).
- Admin registration for `JobSource`, `ExternalJob`, and `FetchLog`, plus explicit SQL queries in `docs/sql/08_external_aggregation_queries.sql`.

### Out of Scope
- Scraping restricted websites (LinkedIn, Indeed, etc.).
- Live HTTP fetching during candidate search requests (fetching happens strictly via scheduled management command).
- Celery, Redis, or Docker workers.
- Admin UI dashboard for managing `job_sources` & viewing `fetch_logs` (Feature 15; Django Admin `/admin/` works immediately in Feature 08).
- Unified search & filtering across internal + external jobs (Feature 10).

---

## 3. Functional Requirements

1. **FR-8.1 (Permitted Source Adapters)**:
   - Only enabled sources (`job_sources.is_enabled == True`) are fetched unless `--source` explicitly targets one.
   - Adapter selection inspects `base_url` / `source_name` to dispatch to `GreenhouseAdapter`, `LeverAdapter`, or `AshbyAdapter` (raising a clear logged error for unsupported source configurations).
2. **FR-8.2 (Normalization & Valid JSON Storage)**:
   - Normalizes external payloads into:
     - `jobs`: `title` (max 255), `description` (plain text), `location` (max 200), `job_type` (mapped safely to `FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERNSHIP`, `REMOTE`), `experience_level` (inferred via title rules or defaulted safely to `MID_LEVEL` / `ENTRY_LEVEL` when unspecified), `origin_type='EXTERNAL'`, `status='ACTIVE'`, `posted_at`.
     - `external_jobs`: `job` (1:1 PK), `source`, `external_reference`, `original_url` (validated `http`/`https`), `source_company_name`, `source_posted_at`, `fetched_at`, `last_seen_at`, `raw_payload` (serialized JSON string satisfying MariaDB `CHECK (json_valid(raw_payload))`).
3. **FR-8.3 (Deduplication & No Cross-Source Merging)**:
   - Uses `(source, external_reference)` as the sole identity key.
   - Two different sources with identical job titles (`"Software Engineer"`) remain separate `Job` + `ExternalJob` records.
4. **FR-8.4 (Multi-Fetch Expiry Verification & Record Preservation)**:
   - Missing from **1** fetch must **not** mark an external job `EXPIRED`.
   - On a `SUCCESS` fetch where `jobs_fetched > 0`, the aggregator queries the last `N` (`2`) completed `SUCCESS` `FetchLog` runs for that `source`. Any `ACTIVE` `ExternalJob` for that source whose `last_seen_at` is older than the `N`-th most recent successful run's `started_at` (meaning it was missed in at least `N` consecutive successful fetches) is transitioned `ACTIVE -> EXPIRED` (setting `expires_at = now` and logging `"Verified absent across N consecutive fetches"` in `job_status_history`).
   - On a `FAILED` or `PARTIAL_SUCCESS` fetch (or `0` fetched items), expiry verification is **skipped** so an API outage never falsely expires valid jobs.
   - Expired external jobs are **never deleted**; they remain preserved in `jobs` and `external_jobs` (and remain visible on `/jobs/<job_id>/` with an `EXPIRED` badge so saved bookmarks stay valid).
5. **FR-8.5 (Fetch Logging & Error Handling)**:
   - Every source run creates a `FetchLog` row (`RUNNING` -> `SUCCESS`, `PARTIAL_SUCCESS`, or `FAILED`), tracking `started_at`, `completed_at`, `jobs_fetched`, `jobs_added`, `jobs_updated`, and `error_summary` (network timeouts, HTTP 4xx/5xx, malformed JSON, or per-record normalization errors).
   - One failing source or malformed item must not crash the remaining sources.

---

## 4. User Stories

- **As an administrator/operator**, I want a Django management command (`fetch_external_jobs`) I can run manually or via `cron` to pull jobs from Greenhouse, Lever, and Ashby and inspect `fetch_logs`.
- **As the platform**, I want external jobs deduplicated cleanly per source and verified absent across multiple fetches before marking them `EXPIRED`, so temporary API hiccups don't wipe out active listings.
- **As a candidate**, I want to view an external job's details, see which external company and job board it came from, click through to the original application URL when active, and clearly see if a listing has expired.

---

## 5. Expected User Interface

- **Job Detail Page (`templates/jobs/job_detail.html`)**:
  - When `job.origin_type == 'EXTERNAL'`:
    - Displays `EXTERNAL` badge, `source_company_name` (if present), and `"Source: <source_name>"` badge.
    - If `job.status == 'ACTIVE'`: `"Candidate Actions"` card displays `"Apply on External Site"` (`<a href="{{ external_detail.original_url }}" target="_blank" rel="noopener noreferrer">`) plus disabled `"Save Job (Feature 11)"` button.
    - If `job.status == 'EXPIRED'` (or `CLOSED`/`INACTIVE`): displays a clear warning alert `"This external job listing has expired and is no longer accepting applications."` and disables the external apply button, while keeping the job details readable.
- **Django Admin (`/admin/`)**:
  - Manage `JobSource` (`is_enabled`, `base_url`, `source_type`) and inspect `FetchLog` and `ExternalJob` records.

---

## 6. Backend Logic

1. **Models (`apps/jobs/models.py`)**:
   - `JobSource`, `ExternalJob`, `FetchLog` (`managed = False`).
2. **Adapters (`apps/jobs/aggregators/`)**:
   - `base.py`: `NormalizedExternalJob` dataclass, HTML stripping utility, `map_job_type()`, `infer_experience_level()`, `BaseJobAdapter` (`fetch_jobs(source)` using `requests.get(url, timeout=15)`).
   - `greenhouse.py`: parses `payload.get("jobs", [])` -> `id`, `title`, `content`, `location.name`, `absolute_url`, `updated_at`.
   - `lever.py`: parses list of postings -> `id`, `text`, `descriptionPlain`/`description`, `categories.location`, `categories.commitment`, `workplaceType`, `hostedUrl`/`applyUrl`, `createdAt` (epoch ms).
   - `ashby.py`: parses `payload.get("jobs", [])` -> `id`, `title`, `descriptionPlain`/`descriptionHtml`, `location`, `isRemote`, `employmentType`, `jobUrl`, `publishedAt`.
   - `registry.py`: `get_adapter_for_source(source)` selects adapter cleanly by URL host (`boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com`).
3. **Sync & Expiry Service (`apps/jobs/services/aggregation.py`)**:
   - `sync_job_source(source, dry_run=False)`:
     - Creates `FetchLog(fetch_status='RUNNING')` outside item transactions so the log persists even if an API error occurs!
     - Iterates normalized records; each record upserts `Job` + `ExternalJob` inside its own `transaction.atomic()` savepoint so one bad record increments error count (`PARTIAL_SUCCESS`) without aborting valid records.
     - Updates `source.last_fetch_at` and runs `verify_and_expire_missing_jobs(source, threshold=2)` only when `fetch_status == 'SUCCESS'` and `jobs_fetched > 0`.
4. **Management Command (`apps/jobs/management/commands/fetch_external_jobs.py`)**:
   - Supports `--source <name_or_id>` and `--dry-run`, printing a clear summary per source (`fetched`, `added`, `updated`, `expired`, `status`).

---

## 7. Database Tables Involved

| Table | Role in Feature 08 | Schema Change Needed? |
|---|---|---|
| `job_sources` | Stores configured permitted external API sources | **No** |
| `jobs` | Stores normalized base job fields (`origin_type='EXTERNAL'`) | **No** |
| `external_jobs` | 1:1 subtype storing `source_id`, `external_reference`, `original_url`, `last_seen_at`, `raw_payload` | **No** |
| `fetch_logs` | Stores per-run fetch metrics, status, and error summaries | **No** |
| `job_status_history` | Logs `ACTIVE -> EXPIRED` (and `EXPIRED -> ACTIVE` if restored) transitions | **No** |

---

## 8. Relationships and Constraints

- `job_sources (1) <--- (N) external_jobs` and `job_sources (1) <--- (N) fetch_logs`.
- `jobs (1) <--- (1) external_jobs` (`external_jobs.job_id` PK & FK -> `jobs.job_id`).
- `uq_source_external_reference (source_id, external_reference)`: database-level deduplication constraint.
- `CHECK (json_valid(raw_payload))`: MariaDB JSON constraint satisfied by serializing payloads with `json.dumps(...)`.

---

## 9. URLs and Views Expected

| URL / Command | Name / Entry | Purpose | Access |
|---|---|---|---|
| `/jobs/<int:job_id>/` | `jobs:job_detail` | Updated to render `EXTERNAL` jobs (including preserved `EXPIRED` external listings) | Public (`ACTIVE` & `EXPIRED` external) / `ADMIN` (all) |
| `python manage.py fetch_external_jobs` | Management command | Fetches enabled sources, normalizes, logs, and expires missing jobs | CLI / Cron |

---

## 10. Forms and Validation Rules

- **URL Validation on Normalized External Jobs**:
  - `original_url` must start with `http://` or `https://` (rejecting unsafe schemes like `javascript:` if ever returned by a malformed payload).
- **JSON Validation**:
  - `raw_payload` serialized with `json.dumps(raw_dict, ensure_ascii=False)` before saving so MariaDB `json_valid(raw_payload)` always passes.
- **Per-Item Normalization Guards**:
  - Missing `external_reference`, empty `title`, or invalid `original_url` logs a per-item warning/error (`PARTIAL_SUCCESS`) and skips that item cleanly.

---

## 11. Security Considerations

- **No Unauthorized Scraping**: Only official/permitted public JSON APIs (`Greenhouse`, `Lever`, `Ashby`) are supported.
- **No XSS from External HTML Descriptions**: External HTML descriptions (`content` / `descriptionHtml`) are stripped to plain text during normalization and rendered through Django's auto-escaped templates (`{{ job.description|linebreaksbr }}`), never using `|safe` on external HTML!
- **Safe External Apply Links**: `original_url` is scheme-validated (`http`/`https`) and rendered with `rel="noopener noreferrer"`.
- **SSRF / URL Guard**: Adapter selection validates `base_url` matches the permitted API domains (`boards-api.greenhouse.io`, `api.lever.co`, `api.ashbyhq.com`) and enforces `timeout=15`.

---

## 12. Edge Cases

1. **Job Missing From 1st Fetch, Present in 2nd Fetch**: Remains `ACTIVE`; `last_seen_at` updates on 2nd fetch.
2. **Job Missing From 2 Consecutive Successful Fetches**: Marked `EXPIRED` on 2nd consecutive absence and logged in `job_status_history`.
3. **Previously Expired Job Reappears in API**: Restored `EXPIRED -> ACTIVE` with `job_status_history` entry.
4. **API Outage / Timeout / HTTP 500**: `FetchLog` records `FAILED` + `error_summary`; existing active jobs are **not** expired.
5. **Same Title Across Greenhouse & Lever**: Stored as two distinct jobs (`uq_source_external_reference` scopes uniqueness strictly per `source_id`).
6. **Disabled Source (`is_enabled=False`)**: Skipped by default unless explicitly requested (or skipped with clear notice).

---

## 13. Dependencies

- Feature 01 (`requests` installed, MariaDB connection)
- Feature 07 (`apps.jobs`, `Job`, `JobStatusHistory`, `JobDetailView`)

---

## 14. Testing Scenarios

*(All HTTP requests in tests use `unittest.mock.patch` on `requests.get`—no live network calls during automated tests.)*

1. **Adapter Normalization Tests**:
   - Greenhouse, Lever, and Ashby sample JSON payloads normalize cleanly (`title`, stripped HTML `description`, `location`, `job_type`, `experience_level`, `original_url`, valid JSON `raw_payload`).
   - Unsafe `javascript:` `original_url` or missing `id` is caught safely without crashing the batch (`PARTIAL_SUCCESS`).
2. **Deduplication & Cross-Source Isolation**:
   - Re-fetching the same `(source, external_reference)` updates `last_seen_at` / `jobs_updated` without creating a duplicate row.
   - Identical titles from Greenhouse and Lever produce two separate `Job` + `ExternalJob` rows.
3. **Multi-Fetch Expiry Verification & Preservation**:
   - Fetch 1 adds Job A & Job B (`ACTIVE`).
   - Fetch 2 (`SUCCESS`) omits Job B -> Job B stays `ACTIVE` (only 1 missing fetch!).
   - Fetch 3 (`SUCCESS`) still omits Job B -> Job B becomes `EXPIRED` and `JobStatusHistory` logs `ACTIVE -> EXPIRED`, while Job B remains in DB and viewable at `/jobs/<id>/` with an `EXPIRED` badge.
   - Fetch 4 (`FAILED` timeout) -> Job A stays `ACTIVE` (no false expiry on outage!).
4. **Management Command Test**:
   - `call_command("fetch_external_jobs")` processes enabled sources, skips disabled sources, and records `FetchLog` entries.

---

## 15. Acceptance Criteria

- [x] `JobSource`, `ExternalJob`, and `FetchLog` models map cleanly to `job_sources`, `external_jobs`, and `fetch_logs` without altering the existing MariaDB schema (`makemigrations --check --dry-run` passes).
- [x] Greenhouse, Lever, and Ashby adapters normalize public JSON feeds cleanly using `requests`, stripping HTML safely and storing valid `raw_payload` JSON.
- [x] Deduplication strictly uses `(source_id, external_reference)` and never merges jobs across different sources by title.
- [x] Jobs missing from 1 fetch remain `ACTIVE`; jobs missing across 2 consecutive successful fetches transition to `EXPIRED` with `job_status_history` recorded, and expired jobs remain preserved and viewable.
- [x] `fetch_external_jobs` management command and `fetch_logs` handle API failures gracefully without crashing or falsely expiring jobs.
- [x] `docs/sql/08_external_aggregation_queries.sql` documents explicit MariaDB SQL queries for source counts, fetch log health, and expired external jobs.
- [x] All Feature 08 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/jobs/migrations/0002_external_aggregation_models.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` for `job_sources`, `external_jobs`, `fetch_logs`)
- `apps/jobs/aggregators/__init__.py`
- `apps/jobs/aggregators/base.py`
- `apps/jobs/aggregators/greenhouse.py`
- `apps/jobs/aggregators/lever.py`
- `apps/jobs/aggregators/ashby.py`
- `apps/jobs/aggregators/registry.py`
- `apps/jobs/services/__init__.py`
- `apps/jobs/services/aggregation.py`
- `apps/jobs/management/__init__.py`
- `apps/jobs/management/commands/__init__.py`
- `apps/jobs/management/commands/fetch_external_jobs.py`
- `docs/sql/08_external_aggregation_queries.sql`

### Modified
- `config/settings.py` (`EXTERNAL_EXPIRY_MISSING_FETCHES = 2`)
- `apps/jobs/models.py` (add `JobSource`, `ExternalJob`, `FetchLog`)
- `apps/jobs/admin.py` (register `JobSource`, `ExternalJob`, `FetchLog`)
- `apps/jobs/views.py` (update `JobDetailView` to expose `external_detail` and allow viewing preserved `EXPIRED` external jobs)
- `apps/jobs/tests.py` (add Feature 08 tests)
- `templates/jobs/job_detail.html` (render external source info, external apply link, and expired banner)
- `docs/FEATURE_ROADMAP.md` (update Feature 08 status)

---

## Design Decisions & Questions for Review

1. **Multi-Fetch Expiry Threshold (`EXTERNAL_EXPIRY_MISSING_FETCHES = 2`)**:
   Using `fetch_logs` (`SUCCESS` runs) + `external_jobs.last_seen_at`, we can verify a job was absent across **2 consecutive successful fetches** before marking it `EXPIRED`—with **zero `ALTER TABLE`** changes to `external_jobs`. Does a threshold of `2` consecutive missing successful fetches look right to you?
2. **Visibility of Expired External Jobs on `/jobs/<job_id>/`**:
   Per Section 5.D (*"Preserve external jobs after expiry. Display expired status for expired listings. Preserve saved-job records"*), we propose keeping `/jobs/<job_id>/` viewable (`200 OK` with a clear `EXPIRED` banner and disabled Apply button) for expired external jobs. Do you agree?
