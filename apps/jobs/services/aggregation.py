"""External job aggregation service, deduplication, expiry verification, and fetch logging."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.jobs.aggregators import NormalizedExternalJob, get_adapter_for_source
from apps.jobs.aggregators.base import validate_external_url
from apps.jobs.models import ExternalJob, FetchLog, Job, JobSource, JobStatusHistory
from apps.jobs.services.classification import classify_job


@dataclass(slots=True)
class SourceSyncSummary:
    """Structured result returned by `sync_job_source`."""

    source: JobSource
    fetch_log: FetchLog | None
    fetch_status: str
    jobs_fetched: int = 0
    jobs_added: int = 0
    jobs_updated: int = 0
    jobs_expired: int = 0
    jobs_restored: int = 0
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False


def _deduplicate_batch(items: Iterable[NormalizedExternalJob]) -> list[NormalizedExternalJob]:
    """Keep the first item per `external_reference` within a single API response."""
    seen: set[str] = set()
    unique_items: list[NormalizedExternalJob] = []
    for item in items:
        if item.external_reference in seen:
            continue
        seen.add(item.external_reference)
        unique_items.append(item)
    return unique_items


def _upsert_external_job(
    source: JobSource,
    item: NormalizedExternalJob,
    run_time: datetime,
) -> tuple[bool, bool, Job]:
    """Insert or update one normalized external job inside a savepoint.

    Returns `(was_added, was_restored, job)`.
    """
    validated_url = validate_external_url(item.original_url)
    existing = (
        ExternalJob.objects.select_related("job")
        .filter(source=source, external_reference=item.external_reference)
        .first()
    )

    if existing is None:
        job = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title=item.title,
            description=item.description,
            location=item.location,
            job_type=item.job_type,
            experience_level=item.experience_level,
            status=Job.Status.ACTIVE,
            posted_at=item.source_posted_at or run_time,
        )
        ExternalJob.objects.create(
            job=job,
            source=source,
            external_reference=item.external_reference,
            original_url=validated_url,
            source_company_name=item.source_company_name,
            source_posted_at=item.source_posted_at,
            last_seen_at=run_time,
            raw_payload=item.raw_payload,
        )
        JobStatusHistory.objects.create(
            job=job,
            old_status=None,
            new_status=Job.Status.ACTIVE,
            change_reason=f"Aggregated from {source.source_name}",
        )
        classify_job(job, now=run_time)
        return True, False, job

    job = existing.job
    was_restored = False
    job_fields_to_update: list[str] = []

    if job.status == Job.Status.EXPIRED:
        job.status = Job.Status.ACTIVE
        job_fields_to_update.append("status")
        JobStatusHistory.objects.create(
            job=job,
            old_status=Job.Status.EXPIRED,
            new_status=Job.Status.ACTIVE,
            change_reason=f"Reappeared in {source.source_name}",
        )
        was_restored = True

    field_updates = {
        "title": item.title,
        "description": item.description,
        "location": item.location,
        "job_type": item.job_type,
        "experience_level": item.experience_level,
    }
    for field_name, new_value in field_updates.items():
        if getattr(job, field_name) != new_value:
            setattr(job, field_name, new_value)
            job_fields_to_update.append(field_name)

    if item.source_posted_at and job.posted_at != item.source_posted_at:
        job.posted_at = item.source_posted_at
        job_fields_to_update.append("posted_at")

    if job_fields_to_update:
        job.save(update_fields=job_fields_to_update)

    existing.original_url = validated_url
    existing.source_company_name = item.source_company_name
    existing.source_posted_at = item.source_posted_at
    existing.last_seen_at = run_time
    existing.raw_payload = item.raw_payload
    existing.save(
        update_fields=[
            "original_url",
            "source_company_name",
            "source_posted_at",
            "last_seen_at",
            "raw_payload",
        ]
    )
    if (
        "title" in job_fields_to_update
        or "description" in job_fields_to_update
        or not job.job_categories.exists()
    ):
        classify_job(job, now=run_time)
    return False, was_restored, job


def _expire_missing_jobs(
    source: JobSource,
    seen_references: set[str],
    required_misses: int,
) -> int:
    """Mark `ACTIVE` jobs from `source` `EXPIRED` after `required_misses` clean fetches."""
    if required_misses < 1 or not seen_references:
        return 0

    recent_clean_logs = list(
        FetchLog.objects.filter(
            source=source,
            fetch_status=FetchLog.FetchStatus.SUCCESS,
            jobs_fetched__gt=0,
            completed_at__isnull=False,
        ).order_by("-started_at", "-fetch_log_id")[:required_misses]
    )
    if len(recent_clean_logs) < required_misses:
        return 0

    cutoff_time = recent_clean_logs[-1].started_at
    stale_externals = (
        ExternalJob.objects.select_related("job")
        .filter(
            source=source,
            job__origin_type=Job.OriginType.EXTERNAL,
            job__status=Job.Status.ACTIVE,
        )
        .filter(
            Q(last_seen_at__lt=cutoff_time)
            | Q(last_seen_at__isnull=True, fetched_at__lt=cutoff_time)
        )
        .exclude(external_reference__in=seen_references)
    )

    expired_count = 0
    for ext in stale_externals:
        with transaction.atomic():
            job = ext.job
            if job.status != Job.Status.ACTIVE:
                continue
            job.status = Job.Status.EXPIRED
            job.save(update_fields=["status"])
            JobStatusHistory.objects.create(
                job=job,
                old_status=Job.Status.ACTIVE,
                new_status=Job.Status.EXPIRED,
                change_reason=(
                    f"Missing across {required_misses} consecutive fetches from {source.source_name}"
                ),
            )
            expired_count += 1
    return expired_count


def sync_job_source(
    source: JobSource,
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> SourceSyncSummary:
    """Fetch external jobs from `source`, persist updates, verify expiry, and record `FetchLog`."""
    run_time = now or timezone.now()
    required_misses = int(getattr(settings, "EXTERNAL_EXPIRY_MISSING_FETCHES", 2))

    fetch_log: FetchLog | None = None
    if not dry_run:
        fetch_log = FetchLog.objects.create(
            source=source,
            fetch_status=FetchLog.FetchStatus.RUNNING,
        )
        if now is not None:
            FetchLog.objects.filter(pk=fetch_log.pk).update(started_at=run_time)
            fetch_log.started_at = run_time

    try:
        adapter = get_adapter_for_source(source)
        items = _deduplicate_batch(adapter.fetch_jobs(source))
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"
        if fetch_log is not None:
            fetch_log.fetch_status = FetchLog.FetchStatus.FAILED
            fetch_log.completed_at = now or timezone.now()
            fetch_log.error_summary = error_msg[:2000]
            fetch_log.save(update_fields=["fetch_status", "completed_at", "error_summary"])
        return SourceSyncSummary(
            source=source,
            fetch_log=fetch_log,
            fetch_status=FetchLog.FetchStatus.FAILED,
            errors=[error_msg],
            dry_run=dry_run,
        )

    if dry_run:
        existing_refs = set(
            ExternalJob.objects.filter(
                source=source,
                external_reference__in=[item.external_reference for item in items],
            ).values_list("external_reference", flat=True)
        )
        added = sum(1 for item in items if item.external_reference not in existing_refs)
        updated = len(items) - added
        return SourceSyncSummary(
            source=source,
            fetch_log=None,
            fetch_status=FetchLog.FetchStatus.SUCCESS,
            jobs_fetched=len(items),
            jobs_added=added,
            jobs_updated=updated,
            dry_run=True,
        )

    jobs_added = 0
    jobs_updated = 0
    jobs_restored = 0
    seen_references: set[str] = set()
    item_errors: list[str] = []

    for item in items:
        try:
            with transaction.atomic():
                was_added, was_restored, _job = _upsert_external_job(source, item, run_time)
            seen_references.add(item.external_reference)
            if was_added:
                jobs_added += 1
            else:
                jobs_updated += 1
            if was_restored:
                jobs_restored += 1
        except Exception as exc:
            item_errors.append(f"[{item.external_reference}] {type(exc).__name__}: {exc}")

    if item_errors and (jobs_added + jobs_updated) > 0:
        final_status = FetchLog.FetchStatus.PARTIAL_SUCCESS
    elif item_errors:
        final_status = FetchLog.FetchStatus.FAILED
    else:
        final_status = FetchLog.FetchStatus.SUCCESS

    assert fetch_log is not None
    fetch_log.jobs_fetched = len(items)
    fetch_log.jobs_added = jobs_added
    fetch_log.jobs_updated = jobs_updated
    fetch_log.fetch_status = final_status
    fetch_log.completed_at = now or timezone.now()
    fetch_log.error_summary = "\n".join(item_errors)[:2000] if item_errors else None
    fetch_log.save(
        update_fields=[
            "jobs_fetched",
            "jobs_added",
            "jobs_updated",
            "fetch_status",
            "completed_at",
            "error_summary",
        ]
    )

    source.last_fetch_at = fetch_log.completed_at
    source.save(update_fields=["last_fetch_at"])

    jobs_expired = 0
    if final_status == FetchLog.FetchStatus.SUCCESS and len(items) > 0:
        jobs_expired = _expire_missing_jobs(source, seen_references, required_misses)

    return SourceSyncSummary(
        source=source,
        fetch_log=fetch_log,
        fetch_status=final_status,
        jobs_fetched=len(items),
        jobs_added=jobs_added,
        jobs_updated=jobs_updated,
        jobs_expired=jobs_expired,
        jobs_restored=jobs_restored,
        errors=item_errors,
        dry_run=False,
    )


def sync_enabled_sources(
    *,
    source_name: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
) -> list[SourceSyncSummary]:
    """Run `sync_job_source` for all enabled `JobSource` records (or one named source)."""
    qs = JobSource.objects.filter(is_enabled=True).order_by("source_name")
    if source_name:
        qs = JobSource.objects.filter(source_name__iexact=source_name.strip())
    sources = list(qs)
    return [sync_job_source(source, dry_run=dry_run, now=now) for source in sources]
