# Feature Specification — Multi-Company External Job Aggregation

- **Feature ID**: `08` (Multi-Company Enhancement)
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/external-job-aggregation.md`
- **Related Prior Work**: `docs/features/08_external_job_aggregation.md` (`COMPLETED`), Feature 09 (`COMPLETED`)

---

## 1. Codebase Inspection & Gap Analysis

Before making changes, the existing HireSphere project, MariaDB schema (`jobs`, `job_sources`, `external_jobs`, `fetch_logs`, `job_status_history`, `saved_jobs`), migrations, models, adapters, and ingestion service were inspected.

### Already Implemented (Baseline from Feature 08)
- **Models & Migration**: `Job`, `JobSource`, `ExternalJob`, `FetchLog`, and `JobStatusHistory` exist in `apps/jobs/models.py` (`managed = False`) alongside `apps/jobs/migrations/0002_external_aggregation_models.py` (`SeparateDatabaseAndState` with `CREATE TABLE IF NOT EXISTS` for `test_hiresphere`) and Django Admin registrations in `apps/jobs/admin.py`.
- **ATS Adapters**: `GreenhouseAdapter`, `LeverAdapter`, and `AshbyAdapter` exist under `apps/jobs/aggregators/` using Python `requests`, HTML-to-text sanitization, `http`/`https` URL validation, `raw_payload` JSON storage, and `registry.py`.
- **Aggregation Service & Command**: `apps/jobs/services/aggregation.py` and `python manage.py fetch_external_jobs` perform per-item savepoint upserts, strict `(source_id, external_reference)` deduplication, `FetchLog` recording (`RUNNING` → `SUCCESS` / `PARTIAL_SUCCESS` / `FAILED`), `EXTERNAL_EXPIRY_MISSING_FETCHES = 2` consecutive missing-fetch expiry, `EXPIRED -> ACTIVE` restoration, and automatic Feature 09 classification hooks.
- **Detail Page**: `JobDetailView` (`apps/jobs/views.py`) and `templates/jobs/job_detail.html` display external jobs (including preserved `EXPIRED` external jobs with an expiry warning banner and external apply URL).

### Gaps Identified Against the Multi-Company Requirements
1. **No Configurable Seed Dataset or `seed_job_sources` Command**: `job_sources` currently has `0` rows; adding verified boards currently requires manual entry in Django Admin or shell.
2. **No Balanced ~10 Active External Job Target Coordination**: `sync_enabled_sources` currently ingests *every* job on each API board (hundreds per company), rather than maintaining a balanced target of `~10` active external jobs distributed across multiple companies.
3. **`location` Column Truncation Mismatch**: MariaDB `jobs.location` is `VARCHAR(200)`, whereas `greenhouse.py`, `lever.py`, and `ashby.py` currently slice `location[:255]` (risking `DataError` on long ATS location strings).
4. **Expiry Date (`jobs.expires_at`) & Explicit Closed-Posting Flags**: `NormalizedExternalJob` and `_upsert_external_job` do not yet extract optional expiry dates into `jobs.expires_at`, filter explicitly closed/unlisted provider records, or expire jobs whose `expires_at <= now`.
5. **6-Hour Fedora/Linux Cron Setup & Documentation**: No scheduled cron template/documentation exists yet for running `fetch_external_jobs` every 6 hours.
6. **Additional Test Coverage**: Automated tests do not yet cover balanced 10-active-job multi-company targeting, `<10` non-fabrication, historical expired rows exceeding 10 total records, `expires_at` expiry, or `saved_jobs` foreign-key preservation (`fk_saved_job` uses MariaDB default `RESTRICT` on `jobs.job_id`).
7. **Unified Search Page Boundary (Honest Note)**: Public `/jobs/` browse/search UI displaying internal and external jobs side by side is **Feature 10 (Unified Job Search & Filtering)** and is not yet implemented (`apps/jobs/urls.py` currently serves `/jobs/<job_id>/` and recruiter management routes). This spec establishes the clean backend dataset so Feature 10 can immediately query active `INTERNAL` + `EXTERNAL` jobs together.

---

## 2. Verified Real Public ATS Sources (Seed Dataset)

Live read-only HTTP checks against permitted public ATS endpoints confirmed the following company boards return valid `200 OK` JSON feeds with active postings (observed on 2026-12-04):

| Company Source Name | Provider | Public Endpoint (`base_url`) | Observed Active Feed Size |
|---|---|---|---|
| `Greenhouse: Discord` | Greenhouse | `https://boards-api.greenhouse.io/v1/boards/discord/jobs?content=true` | 32 |
| `Greenhouse: Figma` | Greenhouse | `https://boards-api.greenhouse.io/v1/boards/figma/jobs?content=true` | 135 |
| `Greenhouse: GitLab` | Greenhouse | `https://boards-api.greenhouse.io/v1/boards/gitlab/jobs?content=true` | 237 |
| `Lever: Palantir` | Lever | `https://api.lever.co/v0/postings/palantir?mode=json` | 304 |
| `Lever: Spotify` | Lever | `https://api.lever.co/v0/postings/spotify?mode=json` | 106 |
| `Ashby: Linear` | Ashby | `https://api.ashbyhq.com/posting-api/job-board/linear` | 31 |
| `Ashby: Supabase` | Ashby | `https://api.ashbyhq.com/posting-api/job-board/supabase` | 83 |
| `Ashby: Replit` | Ashby | `https://api.ashbyhq.com/posting-api/job-board/replit` | 38 |

*(Note: `wealthsimple` on Lever timed out at 6s during probing and is excluded; only verified responding boards are included in the configurable JSON seed file `apps/jobs/data/job_sources_seed.json`.)*

### Source Registration Workflow
- **Configurable Seed Dataset**: `apps/jobs/data/job_sources_seed.json` holds the verified public company boards (JSON array of `source_name`, `source_type`, `base_url`, `is_enabled`). New sources can be added by editing JSON or directly via Django Admin (`/admin/jobs/jobsource/`) without editing Python code.
- **Idempotent Seed Command**: `python manage.py seed_job_sources [--file <path>]` creates or updates `JobSource` records (`PUBLIC_API`), preserving admin-toggled `is_enabled` flags on existing sources unless `--reset-enabled` is passed.

---

## 3. Target of 10 Active External Jobs & Balanced Multi-Source Distribution

Configured via `EXTERNAL_TARGET_ACTIVE_JOBS = 10` in `config/settings.py` (overridable via `--target-active <N>` on `fetch_external_jobs`, with `--no-cap` / `0` available for uncapped ingestion when needed).

### Deterministic Multi-Source Algorithm (`sync_enabled_sources`)
During a full sync across all enabled `JobSource` records:
1. **Fetch & Refresh Existing Tracked Jobs First (Every Enabled Source)**:
   - Each enabled source is fetched independently (`requests.get(..., timeout=15)`). A timeout or HTTP error logs `FAILED` in `FetchLog` for that source and continues processing remaining sources.
   - Any job already present in `external_jobs` for that source (`(source_id, external_reference)`) is refreshed (`last_seen_at`, title/description/location/URL updates, `expires_at` checks) so live statuses stay accurate regardless of target cap.
   - Jobs whose `expires_at <= now` or whose source omits them for `EXTERNAL_EXPIRY_MISSING_FETCHES` (`2`) consecutive clean non-empty fetches are marked `EXPIRED` with `JobStatusHistory` entries (`ACTIVE -> EXPIRED`).
   - *Note*: `EXPIRED`, `CLOSED`, and `INACTIVE` external jobs are excluded from the active count and preserved in MariaDB (never capped at 10 total DB rows).
2. **Fill Remaining Active Target Slots Round-Robin Across Companies**:
   - Compute `current_active_external = Job.objects.filter(origin_type='EXTERNAL', status='ACTIVE').count()`.
   - `slots_needed = max(0, target_active - current_active_external)`.
   - Collect unseen candidate jobs per enabled source (skipping any candidate already expired or explicitly closed by the provider).
   - Order sources by **fewest currently active external jobs** first (`active_count ASC`, `source_name ASC`), then pick **1 new job per source in round-robin passes** until either `slots_needed` is filled or all candidate pools are exhausted.
   - **Never fabricate or duplicate**: If enabled sources collectively yield fewer than 10 valid jobs, only those valid jobs are stored (`FetchLog` accurately records fetched vs added vs updated).
   - Record per-source `FetchLog` totals accurately (`jobs_fetched` from API, `jobs_added` persisted, `jobs_updated` refreshed, `fetch_status`, `error_summary`).

---

## 4. Data Normalization, Expiry & Saved-Job Consistency

- **Schema Alignment**: Slice normalized `location` cleanly to `[:200]` matching MariaDB `jobs.location VARCHAR(200)`.
- **Optional Expiry Extraction**: Parse optional `expiresAt` / `closingDate` / `deadline` / `applicationDeadline` fields from provider payloads when present into `NormalizedExternalJob.source_expires_at` -> `Job.expires_at`. Skip/mark closed postings where providers expose explicit closed/unlisted flags (`isListed is False` on Ashby, etc.).
- **Expiry Triggers**:
  - `expires_at` passed (`expires_at <= now`) -> `ACTIVE -> EXPIRED` (`JobStatusHistory`).
  - Missing across `EXTERNAL_EXPIRY_MISSING_FETCHES = 2` consecutive clean non-empty `FetchLog` runs -> `ACTIVE -> EXPIRED` (`JobStatusHistory`).
  - Temporary API failures / timeouts -> logged as `FAILED` in `fetch_logs`; **never** expire existing `ACTIVE` jobs.
- **Saved Jobs Integrity (`saved_jobs`)**:
  - MariaDB `saved_jobs` defines `fk_saved_job FOREIGN KEY (job_id) REFERENCES jobs (job_id)` without cascade delete. Marking missing/expired external postings `EXPIRED` preserves `job_id` cleanly so existing candidate bookmarks remain intact and viewable with the `EXPIRED` warning state.
- **Raw Payload**: Continue storing normalized provider JSON in `external_jobs.raw_payload` from public unauthenticated job-board APIs only (no personal/recruiter PII).

---

## 5. Scheduled Fetching (Every 6 Hours — Fedora / Linux Cron)

- No Celery, Redis, Docker, or Kubernetes.
- Provide `docs/cron/hiresphere_fetch.cron` containing a ready-to-install cron line running every 6 hours:
  ```cron
  0 */6 * * * cd /home/harshlangalia/Projects/HireSphere && /home/harshlangalia/Projects/HireSphere/.venv/bin/python manage.py fetch_external_jobs >> /var/log/hiresphere_fetch.log 2>&1
  ```
- Web views never trigger API fetching on page load.

---

## 6. Testing Plan (Section 11 Coverage)

All automated HTTP tests mock `requests.get` (`unittest.mock.patch`) and execute against MariaDB (`test_hiresphere`):
1. Successful Greenhouse ingestion & normalization (`location[:200]`, HTML stripping).
2. Successful Lever ingestion & normalization.
3. Successful Ashby ingestion & normalization (including `isListed` filtering & `expires_at`).
4. Multiple company sources registered via `seed_job_sources` (configurable JSON + idempotency).
5. Duplicate prevention across repeated runs (`(source_id, external_reference)`).
6. Updating an existing posting cleanly updates fields and `FetchLog.jobs_updated`.
7. Expired posting exclusion (`expires_at` past and 2-fetch absence -> `EXPIRED`, excluded from active counts/queries, historical rows exceeding 10 total records allowed).
8. Temporary API failure (`Timeout` / HTTP 500) logs `FAILED` and preserves active jobs.
9. One failed company source does not block other sources in `sync_enabled_sources`.
10. Running `fetch_external_jobs` multiple times stays balanced and idempotent.
11. Saved external job consistency: an entry in MariaDB `saved_jobs` referencing an external `job_id` stays valid and preserved when that job transitions to `EXPIRED`.
12. Maintaining balanced target of `10` active jobs across multiple sources (round-robin distribution across companies, AND non-fabrication when `<10` exist).

---

## 7. Files Expected to be Created or Modified (After Approval)

### Created
- `apps/jobs/data/job_sources_seed.json` — Configurable seed dataset of verified public Greenhouse, Lever, and Ashby boards.
- `apps/jobs/management/commands/seed_job_sources.py` — Idempotent source registration command.
- `docs/cron/hiresphere_fetch.cron` — 6-hour Fedora/Linux cron schedule reference.

### Modified
- `config/settings.py` — Add `EXTERNAL_TARGET_ACTIVE_JOBS = 10` and `EXTERNAL_JOB_SOURCES_SEED_FILE`.
- `apps/jobs/aggregators/base.py`, `greenhouse.py`, `lever.py`, `ashby.py` — Enforce `location[:200]`, optional `source_expires_at`, and explicit closed/unlisted flag handling.
- `apps/jobs/services/aggregation.py` — Coordinate balanced round-robin target of `10` active external jobs across enabled sources, `expires_at` enforcement, and resilient error isolation.
- `apps/jobs/management/commands/fetch_external_jobs.py` — Wire `--target-active` / `--no-cap` options and per-source balanced reporting.
- `apps/jobs/tests.py` — Expand automated test coverage for all 12 scenarios (including `saved_jobs` SQL integrity verification).
- `docs/features/external-job-aggregation.md`, `docs/features/08_external_job_aggregation.md`, `docs/sql/08_external_aggregation_queries.sql` — Update status and add balanced active-per-source SQL query.

---

## Approval Gate

Please review this specification (`docs/features/external-job-aggregation.md`) and reply to approve (or request adjustments) before implementation begins.
