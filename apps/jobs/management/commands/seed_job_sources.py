"""Management command to seed verified public ATS job sources from JSON config."""

import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.jobs.aggregators.base import validate_external_url
from apps.jobs.models import JobSource


class Command(BaseCommand):
    """Idempotently register verified public ATS boards into `job_sources`."""

    help = "Seed verified multi-company public ATS job boards from a JSON configuration file."

    def add_arguments(self, parser):
        parser.add_argument(
            "--file",
            type=str,
            default=None,
            help="Optional path to a JSON file listing job_sources objects.",
        )
        parser.add_argument(
            "--reset-enabled",
            action="store_true",
            help="Reset `is_enabled` on existing sources to match the seed file.",
        )

    def handle(self, *args, **options):
        seed_path = Path(
            options["file"]
            or getattr(
                settings,
                "EXTERNAL_JOB_SOURCES_SEED_FILE",
                Path(settings.BASE_DIR) / "apps" / "jobs" / "data" / "job_sources_seed.json",
            )
        )
        if not seed_path.is_file():
            raise CommandError(f"Seed file not found: {seed_path}")

        try:
            entries = json.loads(seed_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise CommandError(f"Invalid JSON in {seed_path}: {exc}") from exc

        if not isinstance(entries, list):
            raise CommandError("Job sources seed JSON must contain a top-level list.")

        reset_enabled = bool(options.get("reset_enabled"))
        created_count = 0
        updated_count = 0

        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise CommandError(f"Entry #{idx + 1} in {seed_path} must be a JSON object.")
            source_name = (entry.get("source_name") or "").strip()
            source_type = (entry.get("source_type") or JobSource.SourceType.PUBLIC_API).strip()
            base_url = validate_external_url(entry.get("base_url") or "")
            is_enabled = bool(entry.get("is_enabled", True))

            if not source_name:
                raise CommandError(f"Entry #{idx + 1} is missing `source_name`.")
            if source_type not in JobSource.SourceType.values:
                raise CommandError(
                    f"Invalid source_type '{source_type}' for source '{source_name}'."
                )

            existing = JobSource.objects.filter(source_name=source_name).first()
            if existing is None:
                JobSource.objects.create(
                    source_name=source_name[:150],
                    source_type=source_type,
                    base_url=base_url[:500],
                    is_enabled=is_enabled,
                )
                created_count += 1
            else:
                fields_to_update = []
                if existing.source_type != source_type:
                    existing.source_type = source_type
                    fields_to_update.append("source_type")
                if existing.base_url != base_url[:500]:
                    existing.base_url = base_url[:500]
                    fields_to_update.append("base_url")
                if reset_enabled and existing.is_enabled != is_enabled:
                    existing.is_enabled = is_enabled
                    fields_to_update.append("is_enabled")
                if fields_to_update:
                    existing.save(update_fields=fields_to_update)
                    updated_count += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Job sources seed complete ({seed_path.name}): "
                f"created={created_count}, updated={updated_count}, total_in_db={JobSource.objects.count()}."
            )
        )
