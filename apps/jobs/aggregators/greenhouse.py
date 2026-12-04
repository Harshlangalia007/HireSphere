"""Adapter for Greenhouse public Job Board API (`boards-api.greenhouse.io`)."""

from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from apps.jobs.aggregators.base import (
    BaseJobAdapter,
    NormalizedExternalJob,
    extract_company_from_source,
    normalize_experience_level,
    normalize_job_type,
    parse_timestamp,
    strip_html_to_text,
    validate_external_url,
)
from apps.jobs.models import JobSource


class GreenhouseAdapter(BaseJobAdapter):
    """Fetch and normalize public job listings from Greenhouse boards API."""

    adapter_name = "greenhouse"

    def _build_api_url(self, base_url: str) -> str:
        validated = validate_external_url(base_url)
        parsed = urlparse(validated)
        query_params = dict(parse_qsl(parsed.query))
        query_params.setdefault("content", "true")
        return urlunparse(parsed._replace(query=urlencode(query_params)))

    def fetch_jobs(self, source: JobSource) -> list[NormalizedExternalJob]:
        if not source.base_url:
            raise ValueError(f"JobSource #{source.source_id} has no base_url configured.")

        payload = self._get_json(self._build_api_url(source.base_url))
        raw_jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        fallback_company = extract_company_from_source(source)
        normalized: list[NormalizedExternalJob] = []

        for item in raw_jobs:
            if not isinstance(item, dict):
                continue
            ref = str(item.get("id") or "").strip()
            title = (item.get("title") or "").strip()
            absolute_url = (item.get("absolute_url") or "").strip()
            if not ref or not title or not absolute_url:
                continue

            location_obj = item.get("location") or {}
            location = (
                (location_obj.get("name") or "").strip()
                if isinstance(location_obj, dict)
                else str(location_obj or "").strip()
            )
            description = strip_html_to_text(item.get("content") or "") or title
            is_remote = "remote" in location.lower()

            normalized.append(
                NormalizedExternalJob(
                    external_reference=ref[:255],
                    title=title[:255],
                    description=description,
                    original_url=absolute_url[:1000],
                    location=location[:255] if location else None,
                    job_type=normalize_job_type(title, is_remote=is_remote),
                    experience_level=normalize_experience_level(title),
                    source_company_name=(
                        (item.get("company_name") or "").strip()[:200] or fallback_company
                    ),
                    source_posted_at=parse_timestamp(
                        item.get("updated_at") or item.get("first_published")
                    ),
                    raw_payload=item,
                )
            )
        return normalized
