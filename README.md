# HireSphere — Hybrid Job Portal & Job Aggregation System

**HireSphere** is a college-level BE Information & Communication Technology (ICT) DBMS project that unifies an internal recruitment portal and an external job aggregation system into a single Django + MariaDB platform.

> **Current Status**: Initial project scaffold and documentation structure only. Features are developed incrementally following approved specifications in `docs/features/`.

---

## Core Tech Stack

- **Backend**: Python, Django
- **Database**: MariaDB (InnoDB) via `mysqlclient`
- **Frontend**: Django Templates, Bootstrap 5, CSS3, Vanilla JavaScript
- **External API Client**: Python `requests`
- **Configuration**: `.env` via `python-dotenv`
- **Scheduling**: Cron / Django management commands

---

## Project Structure

```text
HireSphere/
├── config/             # Django configuration (settings, urls, wsgi, asgi)
├── apps/               # Modular Django applications (populated per approved feature)
├── templates/          # Django HTML templates (base layouts in templates/base/)
├── static/             # CSS, JavaScript, and image assets
├── media/              # Uploaded files (resumes, etc. - excluded from Git)
├── docs/               # Roadmap, architecture, database overview, feature specs, SQL
│   ├── FEATURE_ROADMAP.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_OVERVIEW.md
│   ├── features/
│   └── sql/
├── manage.py
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Local Setup Instructions

### 1. System Prerequisites

Ensure the following are installed on your Linux system:
- Python 3 (with `venv`)
- MariaDB Server & Client (`hiresphere` database running locally)
- Build tools and C headers required to compile `mysqlclient` (on Fedora: `python3-devel`, `mariadb-connector-c-devel`, `gcc`, `pkg-config`)
- Git

### 2. Activate Virtual Environment & Install Dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your local values (never commit `.env`):

```bash
cp .env.example .env
```

Update `DJANGO_SECRET_KEY`, `DB_NAME` (`hiresphere`, lowercase), `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` in `.env` to match your local MariaDB setup.

### 4. Verify Django Configuration & Run Server

Once dependencies are installed and `.env` is configured:

```bash
python manage.py check
python manage.py runserver
```

> **Important**: Do **not** run destructive database commands or unreviewed migrations against the existing `hiresphere` database. Schema inspection and model alignment are documented in [Database Overview](docs/DATABASE_OVERVIEW.md).

---

## Documentation Index

- [Feature Roadmap](docs/FEATURE_ROADMAP.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Database Overview](docs/DATABASE_OVERVIEW.md)
