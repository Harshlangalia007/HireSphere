# Feature 10 — Unified Job Search & Filtering

- **Feature ID**: `10`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/10_job_search_and_filtering.md`
- **Dependencies**: Feature 07 (`COMPLETED`), Feature 08 (`COMPLETED`), Feature 09 (`COMPLETED`)

---

## 1. Feature Objective

Provide candidates, recruiters, and anonymous visitors with a unified public job search and filtering interface at `/jobs/` covering both **internal company jobs** and **aggregated external jobs**, powered by Feature 09's `job_categories` classification scores and full pagination, with transparent status labeling for preserved expired external listings.

---

## 2. Scope

### In Scope
- Public `JobSearchView` (`GET /jobs/`, `jobs:job_list`) backed by `JobFilterForm`.
- Filtering across unified `jobs` joined with `internal_jobs__company`, `external_jobs__source`, and `job_categories__category`:
  - Keyword search `q` (`title`, `description`, internal `company_name`, external `source_company_name`)
  - Role category (`role_categories.category_id`)
  - Location (`location__icontains`)
  - Job type (`FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERNSHIP`, `REMOTE`)
  - Experience level (`ENTRY_LEVEL`, `JUNIOR`, `MID_LEVEL`, `SENIOR`, `EXPERIENCED`)
  - Origin type (`ALL`, `INTERNAL`, `EXTERNAL`)
  - Listing status scope: active jobs by default (`ACTIVE`), plus an optional toggle (`include_expired=1` or `status=EXPIRED`) to inspect preserved expired external listings
  - Sorting (`newest` by `-posted_at, -job_id`, or `relevance` ordering by highest category `match_score` when a category filter is active)
- Paginated Bootstrap 5 results (`paginate_by = 12`) preserving active GET query parameters across page links.
- Activating `"Browse Jobs"` in `templates/base/_navbar.html` and adding a search/browse CTA on `templates/core/home.html`.
- Explicit MariaDB SQL documentation in `docs/sql/10_job_search_queries.sql`.

### Out of Scope
- Semantic/vector/AI search or Elasticsearch (pure MariaDB SQL + Django ORM).
- Fetching external ATS APIs during search requests (search strictly reads pre-aggregated MariaDB records).
- Bookmarking (`Feature 11`) and applying (`Feature 12`), though cards prepare clean hooks for both.

---

## 3. Functional Requirements

1. **FR-10.1 (Unified Query Across Internal & External Jobs)**:
   - Public `/jobs/` queries `jobs` across both `INTERNAL` and `EXTERNAL` origins in a single paginated result set without merging or altering source-specific badges.
   - Closed/inactive internal postings (`CLOSED`, `INACTIVE`) are **never** exposed in public search results.
2. **FR-10.2 (Default Active Filtering & Preserved Expired Visibility)**:
   - By default, `/jobs/` displays only `ACTIVE` jobs (`status='ACTIVE'`).
   - Selecting `"Include Expired External Listings"` (or filtering `status='EXPIRED'`) includes `EXTERNAL` jobs with `status='EXPIRED'`, rendering a distinct `EXPIRED` warning badge so preserved historical postings remain discoverable without cluttering active searches.
3. **FR-10.3 (Multi-Criteria Filters & Deduplicated Joins)**:
   - Filtering by `RoleCategory` (`job_categories__category_id`) uses `.distinct()` (or annotation/subquery) so jobs with multiple categories never duplicate in search results.
   - Uses `select_related("internal_detail__company", "external_detail__source")` and `prefetch_related("job_categories__category")` to avoid N+1 query explosions.
4. **FR-10.4 (Pagination & Clean Empty State)**:
   - Renders `12` jobs per page via Django `Paginator`, preserving all active filter parameters across pagination links and showing a `"Reset Filters"` action when 0 jobs match.

---

## 4. Database Tables & Indexes Used

*(No schema changes required.)*
- `jobs` (`idx_job_title`, `idx_job_status`, `idx_job_origin`)
- `internal_jobs`, `companies`
- `external_jobs`, `job_sources`
- `job_categories` (`idx_jc_category`, `idx_jc_score`), `role_categories`

---

## 5. URLs, Views, and Templates

- **URL**: `path("", JobSearchView.as_view(), name="job_list")` inside `apps/jobs/urls.py` -> `/jobs/`
- **Form**: `JobFilterForm` in `apps/jobs/forms.py` (`GET` validation, dynamic `RoleCategory` dropdown choices)
- **Templates**:
  - `templates/jobs/job_list.html` (sidebar/top filter panel + job result cards + pagination controls)
  - `templates/base/_navbar.html` (enable `"Browse Jobs"` link)
  - `templates/core/home.html` (add `"Browse All Jobs"` quick search CTA)

---

## 6. Testing Scenarios

1. Combined search returns both active `INTERNAL` and active `EXTERNAL` jobs and excludes `CLOSED`/`INACTIVE` internal jobs.
2. Default view excludes `EXPIRED` external jobs; enabling the expired filter surfaces `EXPIRED` external jobs with `EXPIRED` badge.
3. Keyword search (`q`) matches job title, description, internal company name, and external `source_company_name`.
4. Combining multiple filters (`category`, `origin_type`, `job_type`, `experience_level`, `location`) narrows results accurately with zero duplicate rows.
5. Category filtering + relevance ordering ranks higher `match_score` jobs first.
6. Pagination across >12 matching jobs preserves filter query parameters on page 2.

---

## 7. Acceptance Criteria

- [x] `/jobs/` displays active internal and external jobs together with source badges, company/source names, and Feature 09 category pills.
- [x] All filters (`q`, `category`, `location`, `job_type`, `experience_level`, `origin_type`, expired toggle, `sort`) work independently and in combination without N+1 queries or duplicate rows.
- [x] Pagination preserves active query parameters cleanly.
- [x] `"Browse Jobs"` link is active in `_navbar.html`.
- [x] `docs/sql/10_job_search_queries.sql` documents the unified filter & score-ranked SQL queries.
- [x] All Feature 10 tests pass against MariaDB (`test_hiresphere`).

---

## Design Decisions & Questions for Review

1. **Default Handling of Expired External Jobs on `/jobs/`**:
   We propose defaulting `/jobs/` to **`ACTIVE` jobs only** and providing a filter option (`"Include Expired External Listings"`) to view `EXPIRED` external postings cleanly with an `EXPIRED` badge. Does this default work for you, or would you rather show expired external jobs mixed into page results by default?
2. **Cards Per Page**:
   We propose `12` jobs per page (`paginate_by = 12`). Is `12` a good page size?
