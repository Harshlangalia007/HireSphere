"""Management command to seed baseline ICT role categories and weighted keywords."""

from django.core.management.base import BaseCommand

from apps.jobs.services.classification import seed_starter_rules


class Command(BaseCommand):
    """Idempotently seed starter `role_categories`, `keywords`, and `category_keywords`."""

    help = "Seed default ICT role categories, keywords, and weights for job classification."

    def handle(self, *args, **options):
        cats_created, kws_created, rules_upserted = seed_starter_rules()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded classification rules: categories_created={cats_created}, "
                f"keywords_created={kws_created}, rules_upserted={rules_upserted}."
            )
        )
