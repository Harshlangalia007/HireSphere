"""Management command to classify jobs into `job_keywords` and `job_categories`."""

from django.core.management.base import BaseCommand, CommandError

from apps.jobs.models import Job
from apps.jobs.services.classification import classify_jobs_queryset


class Command(BaseCommand):
    """Run rule-based keyword classification across jobs."""

    help = "Classify unclassified jobs, a specific --job-id, or --all jobs."

    def add_arguments(self, parser):
        parser.add_argument(
            "--job-id",
            type=int,
            default=None,
            help="Optional single job_id to classify or reclassify.",
        )
        parser.add_argument(
            "--all",
            action="store_true",
            help="Reclassify all jobs instead of only unclassified jobs.",
        )

    def handle(self, *args, **options):
        job_id = options.get("job_id")
        classify_all = bool(options.get("all"))

        if job_id is not None:
            queryset = Job.objects.filter(job_id=job_id)
            if not queryset.exists():
                raise CommandError(f"Job #{job_id} does not exist.")
        elif classify_all:
            queryset = Job.objects.all().order_by("job_id")
        else:
            queryset = Job.objects.filter(job_categories__isnull=True).order_by("job_id")

        processed = classify_jobs_queryset(queryset)
        self.stdout.write(
            self.style.SUCCESS(f"Classified {processed} job(s).")
        )
