"""Management command to fetch external jobs from enabled `job_sources`."""

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import FetchLog, JobSource
from apps.jobs.services.aggregation import sync_job_source


class Command(BaseCommand):
    """Synchronize external jobs from enabled public ATS job feeds."""

    help = "Fetch and normalize external job listings from configured job sources."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            type=str,
            default=None,
            help="Optional exact source_name to fetch instead of all enabled sources.",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Fetch and count changes without writing jobs or fetch logs to MariaDB.",
        )

    def handle(self, *args, **options):
        source_name = options.get("source")
        dry_run = bool(options.get("dry_run"))

        if source_name:
            sources = list(JobSource.objects.filter(source_name__iexact=source_name.strip()))
            if not sources:
                raise CommandError(f"No JobSource found matching '{source_name}'.")
        else:
            sources = list(JobSource.objects.filter(is_enabled=True).order_by("source_name"))

        if not sources:
            self.stdout.write(self.style.WARNING("No enabled job sources found."))
            return

        total_added = 0
        total_updated = 0
        total_expired = 0

        for source in sources:
            if not source.is_enabled:
                self.stdout.write(
                    self.style.WARNING(
                        f"Source '{source.source_name}' is disabled; running because --source was specified."
                    )
                )
            summary = sync_job_source(source, dry_run=dry_run)
            total_added += summary.jobs_added
            total_updated += summary.jobs_updated
            total_expired += summary.jobs_expired

            prefix = "[DRY RUN] " if dry_run else ""
            message = (
                f"{prefix}{source.source_name}: status={summary.fetch_status}, "
                f"fetched={summary.jobs_fetched}, added={summary.jobs_added}, "
                f"updated={summary.jobs_updated}, expired={summary.jobs_expired}, "
                f"restored={summary.jobs_restored}"
            )
            if summary.fetch_status == FetchLog.FetchStatus.FAILED:
                self.stderr.write(self.style.ERROR(f"{message} | errors={'; '.join(summary.errors)}"))
            elif summary.fetch_status == FetchLog.FetchStatus.PARTIAL_SUCCESS:
                self.stdout.write(
                    self.style.WARNING(f"{message} | errors={'; '.join(summary.errors)}")
                )
            else:
                self.stdout.write(self.style.SUCCESS(message))

        self.stdout.write(
            f"Completed sync across {len(sources)} source(s): "
            f"added={total_added}, updated={total_updated}, expired={total_expired}."
        )
