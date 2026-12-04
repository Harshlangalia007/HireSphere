"""Adapter for Ashby public Job Board API (`api.ashbyhq.com/posting-api/job-board`)."""

from apps.jobs.aggregators.base import (
    BaseJobAdapter,
    NormalizedExternalJob,
    extract_company_from_source,
    is_explicitly_closed_item,
    normalize_experience_level,
    normalize_job_type,
    normalize_location,
    parse_expiry_timestamp,
    parse_timestamp,
    strip_html_to_text,
)
from apps.jobs.models import JobSource


class AshbyAdapter(BaseJobAdapter):
    """Fetch and normalize public job postings from Ashby's public posting API."""

    adapter_name = "ashby"

    def fetch_jobs(self, source: JobSource) -> list[NormalizedExternalJob]:
        if not source.base_url:
            raise ValueError(f"JobSource #{source.source_id} has no base_url configured.")

        payload = self._get_json(source.base_url)
        raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        fallback_company = extract_company_from_source(source)
        normalized: list[NormalizedExternalJob] = []

        for item in raw_jobs:
            if not isinstance(item, dict) or is_explicitly_closed_item(item):
                continue
            ref = str(item.get("id") or "").strip()
            title = (item.get("title") or "").strip()
            job_url = (item.get("jobUrl") or item.get("applyUrl") or "").strip()
            if not ref or not title or not job_url:
                continue

            location = normalize_location(item.get("location"))
            is_remote = bool(item.get("isRemote")) or bool(
                location and "remote" in location.lower()
            )
            employment_type = (item.get("employmentType") or "").strip()

            description = (item.get("descriptionPlain") or "").strip()
            if not description:
                description = strip_html_to_text(item.get("descriptionHtml") or "")
            if not description:
                description = title

            normalized.append(
                NormalizedExternalJob(
                    external_reference=ref[:255],
                    title=title[:255],
                    description=description,
                    original_url=job_url[:1000],
                    location=location,
                    job_type=normalize_job_type(employment_type, is_remote=is_remote),
                    experience_level=normalize_experience_level(title, employment_type),
                    source_company_name=fallback_company,
                    source_posted_at=parse_timestamp(item.get("publishedAt")),
                    source_expires_at=parse_expiry_timestamp(item),
                    raw_payload=item,
                )
            )
        return normalized
