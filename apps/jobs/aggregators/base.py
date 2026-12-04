"""Base classes, normalization helpers, and HTML sanitization for ATS adapters."""

from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone
from html import unescape
import re
from typing import Any
from urllib.parse import urlparse

import requests

from apps.jobs.models import Job, JobSource

_BLOCK_TAG_RE = re.compile(r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr)[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


@dataclass(slots=True)
class NormalizedExternalJob:
    """Normalized external job record produced by an ATS adapter."""

    external_reference: str
    title: str
    description: str
    original_url: str
    location: str | None = None
    job_type: str = Job.JobType.FULL_TIME
    experience_level: str = Job.ExperienceLevel.MID_LEVEL
    source_company_name: str | None = None
    source_posted_at: datetime | None = None
    source_expires_at: datetime | None = None
    raw_payload: dict[str, Any] | list[Any] | None = None


def strip_html_to_text(raw_html: str) -> str:
    """Convert ATS HTML job descriptions into clean, readable plain text."""
    if not raw_html:
        return ""
    text = unescape(raw_html)
    # Handle double-encoded entities commonly returned by Greenhouse boards API.
    if "<" in text or "&lt;" in text:
        text = unescape(text)
    text = _BLOCK_TAG_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return _MULTI_NEWLINE_RE.sub("\n\n", cleaned).strip()


def validate_external_url(url: str) -> str:
    """Ensure external application URL uses HTTP or HTTPS."""
    candidate = (url or "").strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"Invalid external job URL: {url!r}")
    return candidate[:1000]


def normalize_job_type(raw_type: str | None, is_remote: bool = False) -> str:
    """Map raw commitment/employment strings to `Job.JobType`."""
    if is_remote:
        return Job.JobType.REMOTE
    text = (raw_type or "").strip().lower()
    if "intern" in text:
        return Job.JobType.INTERNSHIP
    if "part" in text:
        return Job.JobType.PART_TIME
    if any(token in text for token in ("contract", "freelance", "temp", "consult")):
        return Job.JobType.CONTRACT
    if "remote" in text:
        return Job.JobType.REMOTE
    return Job.JobType.FULL_TIME


def normalize_experience_level(title: str, raw_level: str | None = None) -> str:
    """Infer `Job.ExperienceLevel` conservatively from title and raw hints."""
    combined = f"{title} {raw_level or ''}".lower()
    if any(token in combined for token in ("intern", "entry", "graduate", "fresher", "new grad")):
        return Job.ExperienceLevel.ENTRY_LEVEL
    if re.search(r"\b(?:junior|jr\.?)\b", combined):
        return Job.ExperienceLevel.JUNIOR
    if any(
        token in combined
        for token in ("principal", "distinguished", "director", "vp ", "head of", "architect")
    ):
        return Job.ExperienceLevel.EXPERIENCED
    if re.search(r"\b(?:senior|sr\.?|staff|lead)\b", combined):
        return Job.ExperienceLevel.SENIOR
    return Job.ExperienceLevel.MID_LEVEL


def parse_timestamp(value: str | int | float | None) -> datetime | None:
    """Parse ISO-8601 strings or epoch milliseconds into UTC-aware datetimes."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000.0 if value > 1e11 else float(value)
        return datetime.fromtimestamp(seconds, tz=dt_timezone.utc)
    if isinstance(value, str):
        raw = value.strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if dt.tzinfo is None:
            return dt.replace(tzinfo=dt_timezone.utc)
        return dt.astimezone(dt_timezone.utc)
    return None


def normalize_location(raw_location: Any) -> str | None:
    """Normalize optional location text cleanly within MariaDB `VARCHAR(200)`."""
    if raw_location is None:
        return None
    text = str(raw_location).strip()
    return text[:200] if text else None


def is_explicitly_closed_item(item: dict[str, Any]) -> bool:
    """Detect whether an ATS item explicitly flags the posting as closed or unlisted."""
    if item.get("isListed") is False:
        return True
    raw_status = str(item.get("status") or "").strip().lower()
    return raw_status in {"closed", "expired", "archived", "inactive", "filled"}


def parse_expiry_timestamp(item: dict[str, Any]) -> datetime | None:
    """Extract optional expiry/closing timestamp from common ATS payload keys."""
    for key in (
        "expiresAt",
        "expires_at",
        "closingDate",
        "closing_date",
        "applicationDeadline",
        "deadline",
    ):
        if item.get(key):
            parsed = parse_timestamp(item.get(key))
            if parsed is not None:
                return parsed
    return None


def extract_company_from_source(source: JobSource) -> str | None:
    """Derive a clean company label from `source.source_name` (e.g. 'Greenhouse: Stripe')."""
    name = (source.source_name or "").strip()
    for separator in (":", " - ", "|"):
        if separator in name:
            _, suffix = name.split(separator, 1)
            cleaned = suffix.strip()
            if cleaned:
                return cleaned[:200]
    return None


class BaseJobAdapter:
    """Abstract base class for public ATS JSON API adapters."""

    adapter_name = "base"
    request_timeout_seconds = 15

    def _get_json(self, url: str) -> Any:
        target_url = validate_external_url(url)
        response = requests.get(
            target_url,
            timeout=self.request_timeout_seconds,
            headers={
                "Accept": "application/json",
                "User-Agent": "HireSphereAggregator/1.0 (+https://github.com/hiresphere)",
            },
        )
        response.raise_for_status()
        return response.json()

    def fetch_jobs(self, source: JobSource) -> list[NormalizedExternalJob]:
        """Fetch and normalize all currently open jobs for `source`."""
        raise NotImplementedError("Subclasses must implement fetch_jobs().")
