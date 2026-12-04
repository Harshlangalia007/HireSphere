"""Deterministic rule-based keyword classification engine (`Score = 5T + 2K + C`)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import re

from django.db import transaction
from django.utils import timezone

from apps.jobs.models import CategoryKeyword, Job, JobCategory, JobKeyword, Keyword, RoleCategory

CLASSIFICATION_MIN_SCORE = Decimal("6.00")

STARTER_CLASSIFICATION_RULES: dict[str, tuple[str, dict[str, str]]] = {
    "Backend Engineering": (
        "Server-side APIs, databases, distributed systems, and backend services.",
        {
            "backend": "3.00",
            "django": "4.00",
            "fastapi": "4.00",
            "flask": "3.50",
            "spring boot": "4.00",
            "node.js": "3.50",
            "express": "3.00",
            "postgresql": "2.50",
            "mariadb": "2.50",
            "mysql": "2.00",
            "rest api": "2.50",
            "graphql": "2.50",
            "microservices": "3.00",
            "python": "1.50",
            "java": "2.50",
            "golang": "3.50",
            "go": "2.50",
            "rust": "3.00",
            "redis": "2.00",
            "celery": "2.50",
        },
    ),
    "Frontend Engineering": (
        "Web user interfaces, client-side frameworks, accessibility, and browser applications.",
        {
            "frontend": "3.50",
            "front-end": "3.50",
            "react": "4.00",
            "angular": "4.00",
            "vue.js": "4.00",
            "typescript": "3.00",
            "javascript": "2.50",
            "html5": "2.50",
            "css3": "2.50",
            "tailwind": "3.00",
            "bootstrap": "2.50",
            "next.js": "3.50",
            "ui/ux": "2.00",
            "webpack": "2.50",
        },
    ),
    "Full-Stack Engineering": (
        "End-to-end product engineering across both frontend interfaces and backend APIs.",
        {
            "full-stack": "4.50",
            "full stack": "4.50",
            "fullstack": "4.50",
            "mern": "4.00",
            "mean": "3.50",
            "django": "2.00",
            "react": "2.00",
            "next.js": "2.50",
            "typescript": "2.00",
            "postgresql": "1.50",
            "rest api": "1.50",
        },
    ),
    "Data Engineering & Analytics": (
        "Data pipelines, ETL workflows, data warehousing, BI dashboards, and analytics.",
        {
            "data engineer": "4.50",
            "data engineering": "4.50",
            "data analyst": "4.50",
            "etl": "4.00",
            "apache spark": "4.00",
            "pyspark": "4.00",
            "airflow": "3.50",
            "kafka": "3.00",
            "snowflake": "3.50",
            "bigquery": "3.50",
            "data warehouse": "3.50",
            "power bi": "3.50",
            "tableau": "3.50",
            "pandas": "2.00",
            "sql": "1.00",
        },
    ),
    "AI / Machine Learning": (
        "Machine learning models, deep learning, NLP, computer vision, and generative AI.",
        {
            "machine learning": "4.50",
            "deep learning": "4.50",
            "pytorch": "4.50",
            "tensorflow": "4.50",
            "scikit-learn": "4.00",
            "nlp": "4.00",
            "computer vision": "4.50",
            "llm": "4.00",
            "generative ai": "4.50",
            "mlops": "4.00",
            "transformers": "3.50",
            "data science": "3.50",
            "python": "0.50",
        },
    ),
    "DevOps & Cloud": (
        "Cloud infrastructure, containers, CI/CD automation, observability, and reliability.",
        {
            "devops": "4.50",
            "kubernetes": "4.50",
            "docker": "3.50",
            "terraform": "4.00",
            "ci/cd": "3.50",
            "ansible": "3.50",
            "aws": "2.50",
            "azure": "2.50",
            "gcp": "2.50",
            "linux": "2.00",
            "site reliability": "4.00",
            "sre": "4.00",
            "prometheus": "3.00",
            "helm": "3.50",
        },
    ),
    "Mobile Development": (
        "Native and cross-platform Android and iOS mobile application development.",
        {
            "android": "4.00",
            "ios": "4.00",
            "flutter": "4.50",
            "react native": "4.50",
            "kotlin": "3.50",
            "swift": "3.50",
            "dart": "3.50",
            "mobile developer": "4.50",
            "xcode": "3.00",
        },
    ),
    "QA & Testing": (
        "Manual testing, automated QA suites, regression testing, and quality engineering.",
        {
            "qa": "4.00",
            "quality assurance": "4.50",
            "selenium": "4.00",
            "playwright": "4.00",
            "cypress": "4.00",
            "pytest": "3.50",
            "junit": "3.50",
            "test automation": "4.50",
            "software testing": "4.00",
            "load testing": "3.50",
        },
    ),
    "Cybersecurity": (
        "Application security, network defense, SOC operations, and vulnerability assessment.",
        {
            "cybersecurity": "4.50",
            "information security": "4.50",
            "penetration testing": "4.50",
            "owasp": "4.00",
            "siem": "4.00",
            "soc analyst": "4.50",
            "vulnerability": "3.00",
            "appsec": "4.50",
            "devsecops": "4.00",
            "iam": "2.50",
        },
    ),
}


@dataclass(slots=True)
class _CategoryAccumulator:
    category: RoleCategory
    title_matches: int = 0
    description_matches: int = 0
    weight_sum: Decimal = Decimal("0.00")
    distinct_keywords: int = 0


def compile_keyword_pattern(keyword_text: str) -> re.Pattern[str]:
    """Compile a boundary-safe literal pattern preventing partial-word collisions."""
    normalized = keyword_text.strip().lower()
    return re.compile(rf"(?<!\w){re.escape(normalized)}(?!\w)", re.IGNORECASE)


def seed_starter_rules() -> tuple[int, int, int]:
    """Idempotently seed baseline role categories, keywords, and weights.

    Returns `(categories_created, keywords_created, rules_upserted)`.
    """
    categories_created = 0
    keywords_created = 0
    rules_upserted = 0
    keyword_cache: dict[str, Keyword] = {}

    with transaction.atomic():
        for category_name, (description, keyword_weights) in STARTER_CLASSIFICATION_RULES.items():
            category, cat_created = RoleCategory.objects.update_or_create(
                category_name=category_name,
                defaults={"description": description},
            )
            if cat_created:
                categories_created += 1

            for raw_kw, raw_weight in keyword_weights.items():
                kw_text = raw_kw.strip().lower()
                keyword = keyword_cache.get(kw_text)
                if keyword is None:
                    keyword, kw_created = Keyword.objects.get_or_create(keyword_text=kw_text)
                    if kw_created:
                        keywords_created += 1
                    keyword_cache[kw_text] = keyword

                weight = Decimal(raw_weight)
                existing_rule = CategoryKeyword.objects.filter(
                    category=category, keyword=keyword
                ).first()
                if existing_rule is None:
                    CategoryKeyword.objects.create(
                        category=category, keyword=keyword, weight=weight
                    )
                elif existing_rule.weight != weight:
                    CategoryKeyword.objects.filter(
                        category=category, keyword=keyword
                    ).update(weight=weight)
                rules_upserted += 1

    return categories_created, keywords_created, rules_upserted


def classify_job(job: Job, *, now: datetime | None = None) -> list[JobCategory]:
    """Classify a single `Job` using `Score = 5T + 2K + C` with specificity safeguards."""
    classified_at = now or timezone.now()
    rules = list(CategoryKeyword.objects.select_related("category", "keyword"))

    if not rules:
        with transaction.atomic():
            JobKeyword.objects.filter(job=job).delete()
            JobCategory.objects.filter(job=job).delete()
        return []

    title_text = (job.title or "").lower()
    desc_text = (job.description or "").lower()

    # Evaluate each referenced keyword once regardless of how many categories share it.
    unique_keywords: dict[int, Keyword] = {}
    for rule in rules:
        unique_keywords.setdefault(rule.keyword_id, rule.keyword)

    matched_counts: dict[int, tuple[int, int]] = {}
    job_keyword_rows: list[JobKeyword] = []
    for keyword_id, keyword in unique_keywords.items():
        if not keyword.keyword_text.strip():
            continue
        pattern = compile_keyword_pattern(keyword.keyword_text)
        t_count = len(pattern.findall(title_text))
        d_count = len(pattern.findall(desc_text))
        if t_count + d_count > 0:
            matched_counts[keyword_id] = (t_count, d_count)
            job_keyword_rows.append(
                JobKeyword(
                    job=job,
                    keyword=keyword,
                    title_match_count=t_count,
                    description_match_count=d_count,
                )
            )

    accumulators: dict[int, _CategoryAccumulator] = {}
    for rule in rules:
        counts = matched_counts.get(rule.keyword_id)
        if counts is None:
            continue
        t_count, d_count = counts
        acc = accumulators.get(rule.category_id)
        if acc is None:
            acc = _CategoryAccumulator(category=rule.category)
            accumulators[rule.category_id] = acc
        acc.title_matches += t_count
        acc.description_matches += d_count
        acc.weight_sum += rule.weight
        acc.distinct_keywords += 1

    qualifying_rows: list[JobCategory] = []
    for acc in accumulators.values():
        score = Decimal(5 * acc.title_matches + 2 * acc.description_matches) + acc.weight_sum
        passes_specificity = acc.title_matches >= 1 or acc.distinct_keywords >= 2
        if score >= CLASSIFICATION_MIN_SCORE and passes_specificity:
            qualifying_rows.append(
                JobCategory(
                    job=job,
                    category=acc.category,
                    match_score=score.quantize(Decimal("0.01")),
                    classified_at=classified_at,
                )
            )

    qualifying_rows.sort(key=lambda row: (-row.match_score, row.category.category_name))

    with transaction.atomic():
        JobKeyword.objects.filter(job=job).delete()
        JobCategory.objects.filter(job=job).delete()
        if job_keyword_rows:
            JobKeyword.objects.bulk_create(job_keyword_rows)
        if qualifying_rows:
            JobCategory.objects.bulk_create(qualifying_rows)

    return qualifying_rows


def classify_jobs_queryset(queryset, *, now: datetime | None = None) -> int:
    """Classify every job in `queryset` and return how many jobs were processed."""
    processed = 0
    for job in queryset.iterator():
        classify_job(job, now=now)
        processed += 1
    return processed
