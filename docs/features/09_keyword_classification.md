# Feature 09 — Rule-Based Keyword Classification

- **Feature ID**: `09`
- **Status**: `AWAITING_APPROVAL`
- **Spec File**: `docs/features/09_keyword_classification.md`
- **Dependencies**: Feature 07 (`COMPLETED`), Feature 08 (`AWAITING_APPROVAL` — implemented prior to Feature 09)

---

## 1. Feature Objective

Document and implement HireSphere's deterministic **Rule-Based Keyword Classification Engine** backed by `role_categories`, `keywords`, `category_keywords`, `job_keywords`, and `job_categories`. Score each job using `Score = 5T + 2K + C` with explicit safeguards so generic keywords (like `Python` alone) do not falsely classify jobs into unrelated categories (like `AI / Machine Learning`), and automatically classify jobs upon creation, edit, and external aggregation.

---

## 2. Exact Classification & Scoring Algorithm (Documented Before Implementation)

### A. Text Normalization & Keyword Matching
1. Given a `Job` (`title`, `description`), normalize both strings to lowercase (`title_text`, `desc_text`).
2. For each `Keyword` (`keyword_text` normalized lowercase, e.g., `"django"`, `"pytorch"`, `"machine learning"`, `"c++"`):
   - Compile a boundary-safe regex pattern:
     `(?<!\w)` + `re.escape(keyword_text)` + `(?!\w)` (case-insensitive).
   - **Why boundary-safe**: Prevents `"java"` from matching `"javascript"`, `"go"` from matching `"google"`, or `"r"` from matching `"react"`, while still matching symbols like `"c++"` or `"node.js"` cleanly.
   - Count occurrences:
     - $t_k$ = count of matches in `title_text` (`job_keywords.title_match_count`)
     - $d_k$ = count of matches in `desc_text` (`job_keywords.description_match_count`)
   - Only keywords with $t_k + d_k > 0$ are inserted into `job_keywords`.

### B. Category Scoring Formula (`Score = 5T + 2K + C`)
For each `RoleCategory` $cat$ and the set $M_{cat}$ of keywords linked to $cat$ via `category_keywords` that matched the job ($t_k + d_k > 0$):
- $T = \sum_{k \in M_{cat}} t_k$ (total title keyword matches for category $cat$)
- $K = \sum_{k \in M_{cat}} d_k$ (total description keyword matches for category $cat$)
- $C = \sum_{k \in M_{cat}} \text{weight}(cat, k)$ (sum of `category_keywords.weight` for distinct matched keywords in $cat$)
- $\text{Score} = 5T + 2K + C$

### C. Safeguards Against Generic Keyword False Positives
To ensure broad keywords like `"python"`, `"sql"`, `"api"`, or `"cloud"` do **not** falsely trigger specialized categories:
1. **Curated Differential Weights (`category_keywords.weight`)**:
   - Generic cross-cutting keywords receive **low weight** (`0.50`–`1.00`) when mapped to specialized categories (or are mapped primarily to their core domain).
   - Domain-defining keywords (e.g., `"pytorch"`, `"tensorflow"`, `"scikit-learn"`, `"machine learning"`, `"deep learning"`, `"nlp"` for **AI / Machine Learning**; `"django"`, `"fastapi"`, `"spring boot"`, `"microservices"` for **Backend Engineering**) receive **high weight** (`3.00`–`5.00`).
2. **Minimum Score & Specificity Gate**:
   A category $cat$ is assigned to `job_categories` **only if BOTH**:
   - $\text{Score} \ge 6.00$ (`CLASSIFICATION_MIN_SCORE = Decimal("6.00")`), **AND**
   - At least **one title match** ($T \ge 1$) **OR** at least **2 distinct matched keywords** ($|M_{cat}| \ge 2$).
3. **Walkthrough Example (`"Backend Django Developer"` mentioning `"Python"` once)**:
   - Title: `"Backend Django Developer"`, Description: `"Build REST APIs using Python and MariaDB."`
   - Against **AI / Machine Learning** (assuming `"python"` has weight `0.50`):
     - Only `"python"` matches once in description: $T = 0, K = 1, C = 0.50, |M_{cat}| = 1$.
     - $\text{Score} = 5(0) + 2(1) + 0.50 = 2.50 < 6.00$ (and $T = 0, |M_{cat}| < 2$) -> **Rejected (NOT classified as AI/ML)**.
   - Against **Backend Engineering** (`"backend"` weight `3.00`, `"django"` weight `4.00`, `"python"` weight `1.50`, `"rest api"` weight `2.50`):
     - Title matches `"backend"` ($1$) + `"django"` ($1$) -> $T = 2$; Description matches `"python"` ($1$) -> $K = 1$; $C = 3.00 + 4.00 + 1.50 = 8.50$.
     - $\text{Score} = 5(2) + 2(1) + 8.50 = 20.50 \ge 6.00$ -> **Classified as Backend Engineering**!

---

## 3. Scope

### In Scope
- Adding `RoleCategory`, `Keyword`, `CategoryKeyword`, `JobKeyword`, and `JobCategory` models in `apps/jobs/models.py` (`managed = False`, using Django 6.x `models.CompositePrimaryKey` for the 3 composite-PK junction tables + `0003_classification_models.py`).
- Classification engine (`apps/jobs/services/classification.py`):
  - `classify_job(job)` runs inside `transaction.atomic()`, clears stale `job_keywords` / `job_categories` for that job, computes matches and scores, and writes fresh `JobKeyword` and qualifying `JobCategory` rows.
  - `classify_jobs_queryset(queryset)` for batch reclassification.
- Management commands:
  - `python manage.py seed_classification_rules`: idempotently seeds baseline `role_categories`, `keywords`, and weighted `category_keywords` (covering Backend, Frontend, Full-Stack, Data Engineering, AI/ML, DevOps/Cloud, Mobile, QA/Testing, Security).
  - `python manage.py classify_jobs [--job-id <id>] [--all]`: classifies unclassified jobs (default) or reclassifies specific/all jobs.
- Automatic classification hooks:
  - Called automatically when an internal job is created or edited (`InternalJobCreateView`, `InternalJobUpdateView`) and when an external job is added or updated (`sync_job_source` in Feature 08).
- Displaying assigned categories (ordered by `match_score DESC`) on `templates/jobs/job_detail.html`.
- Django Admin registration for `RoleCategory`, `Keyword`, `CategoryKeyword`, `JobKeyword`, and `JobCategory`.
- Explicit SQL queries in `docs/sql/09_classification_queries.sql`.

### Out of Scope
- Machine learning / embeddings / LLM classification (explicitly prohibited unless approved).
- Custom Admin UI for managing categories and keywords (Feature 15; Django Admin handles CRUD immediately in Feature 09).
- Category search filter UI on the job search page (Feature 10 — which queries `job_categories` populated here).

---

## 4. Functional Requirements

1. **FR-9.1 (Composite Primary Key ORM Support)**:
   - `CategoryKeyword`, `JobKeyword`, and `JobCategory` must map cleanly to MariaDB's composite primary keys `(category_id, keyword_id)`, `(job_id, keyword_id)`, and `(job_id, category_id)` without altering the existing schema.
2. **FR-9.2 (Deterministic Scoring `5T + 2K + C`)**:
   - `classify_job(job)` computes exact `title_match_count` and `description_match_count`, saves matched `JobKeyword` rows, computes `Score = 5T + 2K + C` per category, applies the minimum score and specificity safeguards, and saves qualifying `JobCategory` rows with `match_score` and `classified_at`.
3. **FR-9.3 (Idempotent Reclassification)**:
   - Re-running `classify_job(job)` after editing a job's title/description or updating category keyword weights cleanly replaces only that job's `job_keywords` and `job_categories` inside `transaction.atomic()` without duplicate key errors.
4. **FR-9.4 (Automatic Hooks)**:
   - Creating or editing an internal job automatically updates its classification.
   - Adding or updating an external job during aggregation automatically classifies it.
5. **FR-9.5 (Starter Taxonomy Seeding)**:
   - `seed_classification_rules` creates clean, non-overlapping default categories and weighted keywords idempotently (`get_or_create` / `update_or_create`).

---

## 5. User Stories

- **As a candidate**, I want jobs automatically tagged with accurate role categories (visible on job details and filterable in Feature 10) without generic words like "Python" polluting AI/ML results.
- **As an administrator**, I want to manage categories, keywords, and weights and re-run `classify_jobs --all` whenever rules are refined.
- **As a developer/evaluator**, I want the classification score (`5T + 2K + C`) stored explicitly in `job_categories.match_score` and `job_keywords` so it can be audited directly via SQL.

---

## 6. Expected User Interface

- **Job Detail Page (`templates/jobs/job_detail.html`)**:
  - Displays assigned `RoleCategory` badges ordered by highest `match_score` (and for `ADMIN` or owning recruiter, optionally displays the numeric `match_score` tooltip/detail).
- **Django Admin (`/admin/`)**:
  - Manage `RoleCategory`, `Keyword`, and `CategoryKeyword` weights, and inspect `JobKeyword` and `JobCategory` assignments.

---

## 7. Database Tables Involved

| Table | Role in Feature 09 | Schema Change Needed? |
|---|---|---|
| `role_categories` | Defines target role categories (`Backend Engineering`, `AI / Machine Learning`, etc.) | **No** |
| `keywords` | Normalized unique keywords (`keyword_text` `UNIQUE`) | **No** |
| `category_keywords` | Weighted M:N mapping between `role_categories` and `keywords` (`weight decimal(5,2)`) | **No** |
| `job_keywords` | Stores per-job keyword match counts (`title_match_count`, `description_match_count`) | **No** |
| `job_categories` | Stores final computed `match_score` and `classified_at` per `(job_id, category_id)` | **No** |

---

## 8. Relationships and Constraints

- `category_keywords`: Composite PK `(category_id, keyword_id)`, FKs to `role_categories` and `keywords`.
- `job_keywords`: Composite PK `(job_id, keyword_id)`, FKs to `jobs` and `keywords`.
- `job_categories`: Composite PK `(job_id, category_id)`, FKs to `jobs` and `role_categories`, indexed by `idx_jc_category` and `idx_jc_score` for fast Feature 10 filtering and sorting.
- All 3 composite-PK tables use `models.CompositePrimaryKey(...)` in Django 6.1.4 with `managed = False`.

---

## 9. URLs and Views Expected

- No new public URLs in Feature 09 (classification runs via service hooks, management commands, and renders category badges on existing `/jobs/<int:job_id>/`).
- Management commands:
  - `python manage.py seed_classification_rules`
  - `python manage.py classify_jobs [--job-id <id>] [--all]`

---

## 10. Forms and Validation Rules

- `CategoryKeyword` weight validation (`weight > 0` in model/admin clean).
- `Keyword.keyword_text` normalized lowercase and stripped (`unique=True`).

---

## 11. Security Considerations

- **ReDoS Prevention**: Keyword patterns use `re.escape(keyword_text)` (literal strings, never user-supplied raw regexes) and are pre-compiled cleanly.
- **Admin-Only Rule Mutation**: Only `ADMIN` users can alter categories, keywords, and weights.

---

## 12. Edge Cases

1. **Empty `role_categories` / `category_keywords` Database**: `classify_job()` exits cleanly with 0 categories assigned without crashing job creation or aggregation.
2. **Substring Collisions**: `"java"` must NOT match `"javascript"`, and `"c"` / `"r"` must NOT match random words containing those letters—handled via `(?<!\w)...(?!\w)` word boundaries (and avoiding ultra-short single-letter keywords unless explicit like `"c#"` / `"c++"`).
3. **Job Edited to Completely Different Role**: Re-running `classify_job()` removes old `job_keywords` and `job_categories` rows for that job before inserting the new matches so stale categories never linger.
4. **Generic Keyword Alone (`"Python"` in a DevOps or Backend job)**: Low weight + `MIN_CATEGORY_SCORE = 6.00` + specificity guard (`T >= 1` or `>= 2` distinct keywords) blocks false AI/ML tagging.
5. **Multiple Qualifying Categories (e.g., Full-Stack + Backend)**: Both qualifying categories are stored in `job_categories`, ranked by `match_score DESC` (highest score wins primary relevance).

---

## 13. Dependencies

- Feature 07 (`Job`, `InternalJobCreateView`, `InternalJobUpdateView`, `JobDetailView`)
- Feature 08 (`sync_job_source` hook for external jobs)

---

## 14. Testing Scenarios

1. **Formula Accuracy (`5T + 2K + C`)**:
   - Construct known title/description match counts and weights; assert exact `job_keywords` (`title_match_count`, `description_match_count`) and exact `job_categories.match_score == Decimal(5*T + 2*K) + C`.
2. **Title vs. Description Weighting**:
   - Title match (`5` pts) outranks equivalent description match (`2` pts).
3. **Boundary & Anti-Generic Safeguards**:
   - `"JavaScript Developer"` does NOT match `"java"`.
   - `"Backend Developer"` mentioning `"Python"` once does NOT get classified under `"AI / Machine Learning"`.
4. **Reclassification & Hooks**:
   - Creating or editing an internal job automatically populates/updates `job_categories`.
   - External job sync automatically classifies added/updated external jobs.
   - `seed_classification_rules` and `classify_jobs` management commands run idempotently.
5. **Composite PK MariaDB Verification**:
   - Verify `CategoryKeyword`, `JobKeyword`, and `JobCategory` CRUD and queries work cleanly against MariaDB `test_hiresphere`.

---

## 15. Acceptance Criteria

- [ ] `RoleCategory`, `Keyword`, `CategoryKeyword`, `JobKeyword`, and `JobCategory` models map cleanly to all 5 MariaDB classification tables (including composite PKs) without altering the existing schema (`makemigrations --check --dry-run` passes).
- [ ] Exact scoring formula `Score = 5T + 2K + C` and anti-generic safeguards are implemented and verified by unit tests.
- [ ] Internal job creation/editing and external job sync automatically classify jobs.
- [ ] `seed_classification_rules` and `classify_jobs` management commands work cleanly and idempotently.
- [ ] Assigned categories appear on `/jobs/<int:job_id>/`.
- [ ] `docs/sql/09_classification_queries.sql` documents explicit MariaDB SQL queries verifying `Score = 5T + 2K + C` directly in SQL across `job_keywords`, `category_keywords`, and `job_categories`.
- [ ] All Feature 09 automated tests pass against MariaDB (`test_hiresphere`).
- [ ] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/jobs/migrations/0003_classification_models.py` (`SeparateDatabaseAndState` + `CREATE TABLE IF NOT EXISTS` for the 5 classification tables)
- `apps/jobs/services/classification.py` (rule-based engine, regex matcher, `classify_job`)
- `apps/jobs/management/commands/seed_classification_rules.py`
- `apps/jobs/management/commands/classify_jobs.py`
- `docs/sql/09_classification_queries.sql`

### Modified
- `apps/jobs/models.py` (add `RoleCategory`, `Keyword`, `CategoryKeyword`, `JobKeyword`, `JobCategory`)
- `apps/jobs/admin.py` (register all 5 classification models)
- `apps/jobs/views.py` (hook `classify_job` into internal job create/update; pass `job_categories` to `JobDetailView`)
- `apps/jobs/services/aggregation.py` (hook `classify_job` when external job is added/updated)
- `apps/jobs/tests.py` (add Feature 09 classification tests)
- `templates/jobs/job_detail.html` (render assigned category badges)
- `docs/FEATURE_ROADMAP.md` (update Feature 09 status)

---

## Design Decisions & Questions for Review

1. **Minimum Classification Threshold (`MIN_CATEGORY_SCORE = 6.00` + Specificity Guard)**:
   Requiring `Score >= 6.00` AND (`T >= 1` OR `>= 2` distinct matched keywords) prevents single generic words like `"Python"` in descriptions from misclassifying jobs as AI/ML. Do you approve these thresholds?
2. **Starter Seed Categories (`seed_classification_rules`)**:
   We propose seeding 8–9 standard ICT role categories (`Backend Engineering`, `Frontend Engineering`, `Full-Stack Engineering`, `Data Engineering & Analytics`, `AI / Machine Learning`, `DevOps & Cloud`, `Mobile Development`, `QA & Testing`, `Cybersecurity`) with curated weighted keywords. Would you like any specific categories added or changed?
