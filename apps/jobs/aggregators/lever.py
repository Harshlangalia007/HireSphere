"""Adapter for Lever public Postings API (`api.lever.co/v0/postings`)."""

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


class LeverAdapter(BaseJobAdapter):
    """Fetch and normalize public job postings from Lever's postings JSON API."""

    adapter_name = "lever"

    def fetch_jobs(self, source: JobSource) -> list[NormalizedExternalJob]:
        if not source.base_url:
            raise ValueError(f"JobSource #{source.source_id} has no base_url configured.")

        payload = self._get_json(source.base_url)
        raw_jobs = payload if isinstance(payload, list) else payload.get("data", []) if isinstance(payload, dict) else []
        fallback_company = extract_company_from_source(source)
        normalized: list[NormalizedExternalJob] = []

        for item in raw_jobs:
            if not isinstance(item, dict) or is_explicitly_closed_item(item):
                continue
            ref = str(item.get("id") or "").strip()
            title = (item.get("text") or "").strip()
            apply_url = (item.get("hostedUrl") or item.get("applyUrl") or "").strip()
            if not ref or not title or not apply_url:
                continue

            categories = item.get("categories") or {}
            if not isinstance(categories, dict):
                categories = {}

            location = normalize_location(categories.get("location"))
            commitment = (categories.get("commitment") or "").strip()
            workplace_type = (item.get("workplaceType") or "").strip().lower()
            is_remote = workplace_type == "remote" or bool(
                location and "remote" in location.lower()
            )

            description = (item.get("descriptionPlain") or "").strip()
            if not description:
                description = strip_html_to_text(item.get("description") or "")
            if not description:
                description = title

            normalized.append(
                NormalizedExternalJob(
                    external_reference=ref[:255],
                    title=title[:255],
                    description=description,
                    original_url=apply_url[:1000],
                    location=location,
                    job_type=normalize_job_type(commitment, is_remote=is_remote),
                    experience_level=normalize_experience_level(title, commitment),
                    source_company_name=fallback_company,
                    source_posted_at=parse_timestamp(item.get("createdAt")),
                    source_expires_at=parse_expiry_timestamp(item),
                    raw_payload=item,
                )
            )
        return normalized
