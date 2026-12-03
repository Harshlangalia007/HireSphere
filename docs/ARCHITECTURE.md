# HireSphere Architecture Overview

## 1. System Purpose

**HireSphere** is a **Hybrid Job Portal & Job Aggregation System** built as a college-level BE Information & Communication Technology (ICT) DBMS project. It brings two workflows into one platform:

1. **Internal Job Portal**: Verified recruiters register with their company, publish internal job openings, review candidate applications, and conduct interview rounds.
2. **External Job Aggregator**: Scheduled management commands periodically fetch publicly available jobs from permitted external APIs (such as Greenhouse, Lever, and Ashby) and store normalized listings alongside internal jobs.

Candidates search and filter both sources in one place—applying directly to internal jobs inside HireSphere and redirecting to the original application URL for external jobs.

---

## 2. Technology Stack & Rationale

| Layer | Choice | Why We Use It |
|---|---|---|
| Language | Python | Clean readability, strong standard library, ideal for Django and data processing. |
| Backend | Django (MVT) | Built-in ORM, authentication, CSRF protection, form validation, admin panel, and management commands. |
| Database | MariaDB (InnoDB) | Relational DBMS supporting foreign keys, transactions, check/unique constraints, indexes, and SQL views. |
| DB Driver | `mysqlclient` | Official C-based MySQL/MariaDB driver recommended by Django for performance and full compatibility. |
| Frontend | Django Templates + Bootstrap 5 + CSS3 | Server-rendered HTML keeps the architecture simple, maintainable, and responsive without SPA complexity. |
| Client Scripts | Vanilla JavaScript | Used only where light interactivity helps (e.g., filter UX or confirmation prompts), keeping code lightweight. |
| External HTTP | Python `requests` | Reliable HTTP client for fetching permitted external job board APIs. |
| Scheduling | Cron + Django management commands | Simple, transparent periodic execution without introducing Celery or Redis overhead. |
| Config & Secrets | `.env` via `python-dotenv` | Keeps database credentials and API keys out of Git history. |

---

## 3. High-Level Directory Structure

```text
HireSphere/
├── config/             # Django project settings, root URLs, WSGI/ASGI entry points
├── apps/               # Modular Django applications (added feature by feature)
├── templates/          # Project-wide HTML templates (Bootstrap 5 base layout in base/)
├── static/             # Static CSS, Vanilla JS, and image assets
├── media/              # User-uploaded files (e.g., candidate resumes; ignored in Git)
├── docs/               # Roadmap, architecture, database overview, feature specs, SQL demos
│   ├── features/       # Detailed specification written & approved before each feature
│   └── sql/            # Explicit MariaDB SQL scripts for academic DBMS demonstration
├── manage.py           # Django CLI utility
├── requirements.txt    # Minimal pinned/constrained Python dependencies
├── .env.example        # Safe template for environment variables
└── .gitignore          # Excludes venv, .env, caches, and uploaded media
```

### Planned Modular App Layout (`apps/`)

As features are approved, Django apps will be organized cleanly under `apps/` (referenced in `INSTALLED_APPS` as `apps.<app_name>` so Python module paths stay explicit without `sys.path` tricks):

- `apps.accounts` — Users, single-role enforcement, authentication, candidate & recruiter profiles, LinkedIn verification.
- `apps.companies` — Companies and recruiter employment associations.
- `apps.jobs` — Internal jobs, external jobs, job sources, status history, fetch logs, search & rule-based classification.
- `apps.applications` — Saved jobs, applications, withdrawal/reapplication history, and interview rounds.
- `apps.administration` — Custom admin dashboards and DBMS statistics/reporting views.

*(No custom apps are created during the initial scaffold; each app is introduced only when its corresponding feature specification is approved.)*

---

## 4. Core Architectural Principles

### Role Model (Single Role per Account)
Every account in `users` has **exactly one** role:
- `CANDIDATE`
- `RECRUITER`
- `ADMIN`

A single user account cannot simultaneously hold multiple roles. Role checks are enforced on the server side in every protected view—never hidden solely in the UI.

### Data & Transaction Integrity
- Multi-step operations (such as posting a job + recording `job_status_history`, or withdrawing/reapplying + preserving attempt history) will run inside `django.db.transaction.atomic()`.
- Existing database records (especially expired jobs, historical applications, and saved-job references) are preserved rather than deleted.

### Rule-Based Classification (No Unapproved ML)
- Jobs are classified into `role_categories` using curated `keywords` and `category_keywords` weights with the scoring formula:
  `Score = 5T + 2K + C`
  where `T` = title matches, `K` = description matches, and `C` = category keyword weight bonus.
- Generic keywords are guarded so broad terms (like `Python` alone) do not falsely classify every job into specialized categories such as AI/ML.

### External Aggregation Ethics & Reliability
- Only permitted public APIs (Greenhouse, Lever, Ashby, etc.) are queried via scheduled management commands—never scraped from restricted sites, and never fetched synchronously during user search requests.
- Jobs missing from a single fetch are not immediately marked expired; absence must be verified across subsequent fetches before transitioning status.

---

## 5. Development Workflow

1. **Plan & Specify**: Create `docs/features/XX_feature_name.md` covering requirements, DB tables, UI, validation, security, edge cases, and tests.
2. **Review & Approve**: Present the specification, explain technical decisions, and wait for explicit approval.
3. **Implement & Test**: Build only the approved feature, write/run tests, and verify behavior.
4. **Document & Commit**: Update `docs/FEATURE_ROADMAP.md` and commit cleanly to Git.
