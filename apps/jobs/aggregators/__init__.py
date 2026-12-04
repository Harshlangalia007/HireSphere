"""Public ATS job board adapters for external job aggregation."""

from apps.jobs.aggregators.ashby import AshbyAdapter
from apps.jobs.aggregators.base import BaseJobAdapter, NormalizedExternalJob
from apps.jobs.aggregators.greenhouse import GreenhouseAdapter
from apps.jobs.aggregators.lever import LeverAdapter
from apps.jobs.aggregators.registry import UnsupportedJobSourceError, get_adapter_for_source

__all__ = [
    "AshbyAdapter",
    "BaseJobAdapter",
    "GreenhouseAdapter",
    "LeverAdapter",
    "NormalizedExternalJob",
    "UnsupportedJobSourceError",
    "get_adapter_for_source",
]
