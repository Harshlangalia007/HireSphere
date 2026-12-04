"""External job aggregation service, deduplication, balanced targeting, expiry, and logging."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.jobs.aggregators import NormalizedExternalJob, get_adapter_for_source
from apps.jobs.aggregators.base import validate_external_url
from apps.jobs.models import ExternalJob, FetchLog, Job, JobSource, JobStatusHistory
from apps.jobs.services.classification import classify_job


@dataclass(slots=True)
class SourceSyncSummary:
    """Structured result returned by `sync_job_source` and `sync_enabled_sources`."""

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


def _is_item_expired(item: NormalizedExternalJob, run_time: datetime) -> bool:
    return item.source_expires_at is not None and item.source_expires_at <= run_time


def _upsert_external_job(
    source: JobSource,
    item: NormalizedExternalJob,
    run_time: datetime,
) -> tuple[bool, bool, bool, Job]:
    """Insert or update one normalized external job inside a savepoint.

    Returns `(was_added, was_restored, was_expired, job)`.
    """
    validated_url = validate_external_url(item.original_url)
    existing = (
        ExternalJob.objects.select_related("job")
        .filter(source=source, external_reference=item.external_reference)
        .first()
    )
    item_expired = _is_item_expired(item, run_time)

    if existing is None:
        initial_status = Job.Status.EXPIRED if item_expired else Job.Status.ACTIVE
        job = Job.objects.create(
            origin_type=Job.OriginType.EXTERNAL,
            title=item.title,
            description=item.description,
            location=item.location,
            job_type=item.job_type,
            experience_level=item.experience_level,
            status=initial_status,
            posted_at=item.source_posted_at or run_time,
            expires_at=item.source_expires_at,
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
            new_status=initial_status,
            change_reason=(
                f"Aggregated from {source.source_name} (already past expires_at)"
                if item_expired
                else f"Aggregated from {source.source_name}"
            ),
        )
        classify_job(job, now=run_time)
        return True, False, item_expired, job

    job = existing.job
    was_restored = False
    was_expired = False
    job_fields_to_update: list[str] = []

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

    if item.source_expires_at != job.expires_at and item.source_expires_at is not None:
        job.expires_at = item.source_expires_at
        job_fields_to_update.append("expires_at")

    effective_expired = item_expired or (
        job.expires_at is not None and job.expires_at <= run_time
    )

    if effective_expired and job.status == Job.Status.ACTIVE:
        job.status = Job.Status.EXPIRED
        job_fields_to_update.append("status")
        JobStatusHistory.objects.create(
            job=job,
            old_status=Job.Status.ACTIVE,
            new_status=Job.Status.EXPIRED,
            change_reason=f"External posting expiry date reached on {source.source_name}",
        )
        was_expired = True
    elif not effective_expired and job.status == Job.Status.EXPIRED:
        job.status = Job.Status.ACTIVE
        job_fields_to_update.append("status")
        JobStatusHistory.objects.create(
            job=job,
            old_status=Job.Status.EXPIRED,
            new_status=Job.Status.ACTIVE,
            change_reason=f"Reappeared in {source.source_name}",
        )
        was_restored = True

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
    return False, was_restored, was_expired, job


def _expire_past_due_jobs(source: JobSource, run_time: datetime) -> int:
    """Expire `ACTIVE` external jobs from `source` whose `expires_at` timestamp has passed."""
    due_externals = ExternalJob.objects.select_related("job").filter(
        source=source,
        job__origin_type=Job.OriginType.EXTERNAL,
        job__status=Job.Status.ACTIVE,
        job__expires_at__isnull=False,
        job__expires_at__lte=run_time,
    )
    expired_count = 0
    for ext in due_externals:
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
                change_reason=f"External posting expiry date reached on {source.source_name}",
            )
            expired_count += 1
    return expired_count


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


def _start_fetch_log(source: JobSource, run_time: datetime, explicit_now: bool) -> FetchLog:
    fetch_log = FetchLog.objects.create(
        source=source,
        fetch_status=FetchLog.FetchStatus.RUNNING,
    )
    if explicit_now:
        FetchLog.objects.filter(pk=fetch_log.pk).update(started_at=run_time)
        fetch_log.started_at = run_time
    return fetch_log


def _finalize_fetch_log(
    fetch_log: FetchLog,
    source: JobSource,
    *,
    jobs_fetched: int,
    jobs_added: int,
    jobs_updated: int,
    final_status: str,
    completed_at: datetime,
    errors: list[str],
) -> None:
    fetch_log.jobs_fetched = jobs_fetched
    fetch_log.jobs_added = jobs_added
    fetch_log.jobs_updated = jobs_updated
    fetch_log.fetch_status = final_status
    fetch_log.completed_at = completed_at
    fetch_log.error_summary = "\n".join(errors)[:2000] if errors else None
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
    source.last_fetch_at = completed_at
    source.save(update_fields=["last_fetch_at"])


def _determine_fetch_status(
    item_errors: list[str],
    jobs_added: int,
    jobs_updated: int,
    jobs_fetched: int,
) -> str:
    if item_errors and (jobs_added + jobs_updated) > 0:
        return FetchLog.FetchStatus.PARTIAL_SUCCESS
    if item_errors and jobs_fetched > 0:
        return FetchLog.FetchStatus.FAILED
    return FetchLog.FetchStatus.SUCCESS


def sync_job_source(
    source: JobSource,
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> SourceSyncSummary:
    """Fetch external jobs from a single `source`, persist updates, verify expiry, and log."""
    run_time = now or timezone.now()
    required_misses = int(getattr(settings, "EXTERNAL_EXPIRY_MISSING_FETCHES", 2))

    fetch_log: FetchLog | None = None
    if not dry_run:
        fetch_log = _start_fetch_log(source, run_time, now is not None)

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
        added = sum(
            1
            for item in items
            if item.external_reference not in existing_refs and not _is_item_expired(item, run_time)
        )
        updated = sum(1 for item in items if item.external_reference in existing_refs)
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
    jobs_expired = 0
    seen_references: set[str] = set()
    item_errors: list[str] = []

    for item in items:
        try:
            with transaction.atomic():
                was_added, was_restored, was_expired, _job = _upsert_external_job(
                    source, item, run_time
                )
            seen_references.add(item.external_reference)
            if was_added:
                jobs_added += 1
            else:
                jobs_updated += 1
            if was_restored:
                jobs_restored += 1
            if was_expired:
                jobs_expired += 1
        except Exception as exc:
            item_errors.append(f"[{item.external_reference}] {type(exc).__name__}: {exc}")

    final_status = _determine_fetch_status(item_errors, jobs_added, jobs_updated, len(items))
    assert fetch_log is not None
    _finalize_fetch_log(
        fetch_log,
        source,
        jobs_fetched=len(items),
        jobs_added=jobs_added,
        jobs_updated=jobs_updated,
        final_status=final_status,
        completed_at=now or timezone.now(),
        errors=item_errors,
    )

    jobs_expired += _expire_past_due_jobs(source, run_time)
    if final_status == FetchLog.FetchStatus.SUCCESS and len(items) > 0:
        jobs_expired += _expire_missing_jobs(source, seen_references, required_misses)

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


def _active_external_counts_by_source() -> dict[int, int]:
    rows = (
        ExternalJob.objects.filter(
            job__origin_type=Job.OriginType.EXTERNAL,
            job__status=Job.Status.ACTIVE,
        )
        .values("source_id")
        .annotate(active_count=Count("job_id"))
    )
    return {row["source_id"]: row["active_count"] for row in rows}


def sync_enabled_sources(
    *,
    source_name: str | None = None,
    dry_run: bool = False,
    now: datetime | None = None,
    target_active: int | None = None,
) -> list[SourceSyncSummary]:
    """Sync enabled sources, balancing up to `target_active` active external jobs round-robin.

    Pass `target_active=0` to disable target capping and ingest all valid feed postings.
    When `source_name` is specified without explicit `target_active`, delegates directly to
    `sync_job_source` for that single source.
    """
    if source_name:
        sources = list(JobSource.objects.filter(source_name__iexact=source_name.strip()))
        return [sync_job_source(source, dry_run=dry_run, now=now) for source in sources]

    effective_target = (
        int(target_active)
        if target_active is not None
        else int(getattr(settings, "EXTERNAL_TARGET_ACTIVE_JOBS", 10))
    )
    sources = list(JobSource.objects.filter(is_enabled=True).order_by("source_name"))
    if not sources:
        return []

    if effective_target <= 0:
        return [sync_job_source(source, dry_run=dry_run, now=now) for source in sources]

    run_time = now or timezone.now()
    required_misses = int(getattr(settings, "EXTERNAL_EXPIRY_MISSING_FETCHES", 2))

    # Phase 1: Fetch feeds independently, refresh already-tracked jobs, and apply expirations.
    source_states: dict[int, dict] = {}
    ordered_source_ids: list[int] = []

    for source in sources:
        ordered_source_ids.append(source.source_id)
        fetch_log: FetchLog | None = None
        if not dry_run:
            fetch_log = _start_fetch_log(source, run_time, now is not None)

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
            source_states[source.source_id] = {
                "summary": SourceSyncSummary(
                    source=source,
                    fetch_log=fetch_log,
                    fetch_status=FetchLog.FetchStatus.FAILED,
                    errors=[error_msg],
                    dry_run=dry_run,
                ),
                "candidates": deque(),
                "failed": True,
            }
            continue

        existing_refs = set(
            ExternalJob.objects.filter(
                source=source,
                external_reference__in=[item.external_reference for item in items],
            ).values_list("external_reference", flat=True)
        )

        existing_items: list[NormalizedExternalJob] = []
        new_candidates: deque[NormalizedExternalJob] = deque()
        for item in items:
            if item.external_reference in existing_refs:
                existing_items.append(item)
            elif not _is_item_expired(item, run_time):
                new_candidates.append(item)

        summary = SourceSyncSummary(
            source=source,
            fetch_log=fetch_log,
            fetch_status=FetchLog.FetchStatus.SUCCESS,
            jobs_fetched=len(items),
            dry_run=dry_run,
        )

        if not dry_run:
            feed_refs: set[str] = {item.external_reference for item in items}
            for item in existing_items:
                try:
                    with transaction.atomic():
                        _added, was_restored, was_expired, _job = _upsert_external_job(
                            source, item, run_time
                        )
                    summary.jobs_updated += 1
                    if was_restored:
                        summary.jobs_restored += 1
                    if was_expired:
                        summary.jobs_expired += 1
                except Exception as exc:
                    summary.errors.append(
                        f"[{item.external_reference}] {type(exc).__name__}: {exc}"
                    )

            summary.jobs_expired += _expire_past_due_jobs(source, run_time)
            if not summary.errors and len(items) > 0:
                assert fetch_log is not None
                _finalize_fetch_log(
                    fetch_log,
                    source,
                    jobs_fetched=len(items),
                    jobs_added=0,
                    jobs_updated=summary.jobs_updated,
                    final_status=FetchLog.FetchStatus.SUCCESS,
                    completed_at=now or timezone.now(),
                    errors=[],
                )
                summary.jobs_expired += _expire_missing_jobs(
                    source, feed_refs, required_misses
                )
        else:
            summary.jobs_updated = len(existing_items)

        source_states[source.source_id] = {
            "summary": summary,
            "candidates": new_candidates,
            "failed": False,
        }

    # Phase 2: Fill remaining active target slots balanced round-robin across healthy sources.
    active_per_source = _active_external_counts_by_source()
    current_active_total = Job.objects.filter(
        origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE
    ).count()
    slots_remaining = max(0, effective_target - current_active_total)

    while slots_remaining > 0:
        eligible_sids = [
            sid
            for sid in ordered_source_ids
            if not source_states[sid]["failed"] and source_states[sid]["candidates"]
        ]
        if not eligible_sids:
            break

        # Always pick the healthy source with fewest currently active external jobs next.
        sid = min(
            eligible_sids,
            key=lambda candidate_sid: (
                active_per_source.get(candidate_sid, 0),
                source_states[candidate_sid]["summary"].source.source_name.lower(),
            ),
        )
        state = source_states[sid]
        candidate = state["candidates"].popleft()
        summary: SourceSyncSummary = state["summary"]

        if dry_run:
            summary.jobs_added += 1
            active_per_source[sid] = active_per_source.get(sid, 0) + 1
            slots_remaining -= 1
            continue

        try:
            with transaction.atomic():
                was_added, _was_restored, was_expired, job = _upsert_external_job(
                    summary.source, candidate, run_time
                )
            if was_added:
                summary.jobs_added += 1
            if not was_expired and job.status == Job.Status.ACTIVE:
                active_per_source[sid] = active_per_source.get(sid, 0) + 1
                slots_remaining -= 1
        except Exception as exc:
            summary.errors.append(
                f"[{candidate.external_reference}] {type(exc).__name__}: {exc}"
            )

    # Phase 3: Persist final FetchLog statistics across non-failed sources.
    if not dry_run:
        completed_at = now or timezone.now()
        for sid in ordered_source_ids:
            state = source_states[sid]
            if state["failed"]:
                continue
            summary = state["summary"]
            fetch_log = summary.fetch_log
            assert fetch_log is not None
            summary.fetch_status = _determine_fetch_status(
                summary.errors,
                summary.jobs_added,
                summary.jobs_updated,
                summary.jobs_fetched,
            )
            _finalize_fetch_log(
                fetch_log,
                summary.source,
                jobs_fetched=summary.jobs_fetched,
                jobs_added=summary.jobs_added,
                jobs_updated=summary.jobs_updated,
                final_status=summary.fetch_status,
                completed_at=completed_at,
                errors=summary.errors,
            )

    return [source_states[sid]["summary"] for sid in ordered_source_ids]
