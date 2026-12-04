"""Adapter selection registry keyed by `JobSource` URL and metadata."""

from urllib.parse import urlparse

from apps.jobs.aggregators.ashby import AshbyAdapter
from apps.jobs.aggregators.base import BaseJobAdapter
from apps.jobs.aggregators.greenhouse import GreenhouseAdapter
from apps.jobs.aggregators.lever import LeverAdapter
from apps.jobs.models import JobSource


class UnsupportedJobSourceError(ValueError):
    """Raised when no adapter matches a configured `JobSource`."""


_HOST_ADAPTER_MAP: list[tuple[str, type[BaseJobAdapter]]] = [
    ("greenhouse.io", GreenhouseAdapter),
    ("lever.co", LeverAdapter),
    ("ashbyhq.com", AshbyAdapter),
]

_NAME_ADAPTER_MAP: list[tuple[str, type[BaseJobAdapter]]] = [
    ("greenhouse", GreenhouseAdapter),
    ("lever", LeverAdapter),
    ("ashby", AshbyAdapter),
]


def get_adapter_for_source(source: JobSource) -> BaseJobAdapter:
    """Resolve the permitted ATS adapter matching `source.base_url` or `source.source_name`."""
    host = urlparse((source.base_url or "").strip()).netloc.lower()
    for host_fragment, adapter_cls in _HOST_ADAPTER_MAP:
        if host_fragment in host:
            return adapter_cls()

    name_lower = (source.source_name or "").strip().lower()
    for name_fragment, adapter_cls in _NAME_ADAPTER_MAP:
        if name_fragment in name_lower:
            return adapter_cls()

    raise UnsupportedJobSourceError(
        f"No adapter configured for JobSource '{source.source_name}' ({source.base_url})."
    )
