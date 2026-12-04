"""Management command to fetch external jobs from enabled `job_sources`."""

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import FetchLog, Job, JobSource
from apps.jobs.services.aggregation import sync_enabled_sources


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
        parser.add_argument(
            "--target-active",
            type=int,
            default=None,
            help="Target number of balanced active external jobs across sources (0 = unlimited).",
        )
        parser.add_argument(
            "--no-cap",
            action="store_true",
            help="Ingest all valid jobs returned by enabled feeds without applying the active target.",
        )

    def handle(self, *args, **options):
        source_name = options.get("source")
        dry_run = bool(options.get("dry_run"))
        target_active = 0 if options.get("no_cap") else options.get("target_active")

        if source_name:
            matched = JobSource.objects.filter(source_name__iexact=source_name.strip()).first()
            if matched is None:
                raise CommandError(f"No JobSource found matching '{source_name}'.")
            if not matched.is_enabled:
                self.stdout.write(
                    self.style.WARNING(
                        f"Source '{matched.source_name}' is disabled; running because --source was specified."
                    )
                )

        summaries = sync_enabled_sources(
            source_name=source_name,
            dry_run=dry_run,
            target_active=target_active,
        )
        if not summaries:
            self.stdout.write(self.style.WARNING("No enabled job sources found."))
            return

        total_added = 0
        total_updated = 0
        total_expired = 0

        for summary in summaries:
            total_added += summary.jobs_added
            total_updated += summary.jobs_updated
            total_expired += summary.jobs_expired

            prefix = "[DRY RUN] " if dry_run else ""
            message = (
                f"{prefix}{summary.source.source_name}: status={summary.fetch_status}, "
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

        active_external = Job.objects.filter(
            origin_type=Job.OriginType.EXTERNAL, status=Job.Status.ACTIVE
        ).count()
        self.stdout.write(
            f"Completed sync across {len(summaries)} source(s): "
            f"added={total_added}, updated={total_updated}, expired={total_expired}, "
            f"active_external_jobs={active_external}."
        )
