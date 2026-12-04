"""Register unmanaged `Application` model in Django state and test DB."""

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("accounts", "0003_candidate_profile_fields"),
        ("jobs", "0004_saved_job_model"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS applications (
                        application_id BIGINT NOT NULL AUTO_INCREMENT,
                        candidate_id BIGINT NOT NULL,
                        job_id BIGINT NOT NULL,
                        attempt_number INT UNSIGNED NOT NULL DEFAULT 1,
                        application_status ENUM('APPLIED', 'UNDER_REVIEW', 'SHORTLISTED', 'REJECTED', 'ACCEPTED', 'WITHDRAWN') NOT NULL DEFAULT 'APPLIED',
                        applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        cover_letter TEXT NULL,
                        PRIMARY KEY (application_id),
                        UNIQUE KEY uq_candidate_job_attempt (candidate_id, job_id, attempt_number),
                        KEY fk_application_job (job_id),
                        KEY idx_application_status (application_status),
                        KEY idx_application_candidate (candidate_id),
                        CONSTRAINT fk_application_candidate FOREIGN KEY (candidate_id) REFERENCES candidates (candidate_id),
                        CONSTRAINT fk_application_job FOREIGN KEY (job_id) REFERENCES internal_jobs (job_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="Application",
                    fields=[
                        ("application_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("attempt_number", models.PositiveIntegerField(default=1)),
                        (
                            "application_status",
                            models.CharField(
                                choices=[
                                    ("APPLIED", "Applied"),
                                    ("UNDER_REVIEW", "Under Review"),
                                    ("SHORTLISTED", "Shortlisted"),
                                    ("REJECTED", "Rejected"),
                                    ("ACCEPTED", "Accepted"),
                                    ("WITHDRAWN", "Withdrawn"),
                                ],
                                default="APPLIED",
                                max_length=20,
                            ),
                        ),
                        ("applied_at", models.DateTimeField(default=django.utils.timezone.now)),
                        ("cover_letter", models.TextField(blank=True, null=True)),
                        (
                            "candidate",
                            models.ForeignKey(
                                db_column="candidate_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="applications",
                                to="accounts.candidate",
                            ),
                        ),
                        (
                            "job",
                            models.ForeignKey(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="applications",
                                to="jobs.internaljob",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Application",
                        "verbose_name_plural": "Applications",
                        "db_table": "applications",
                        "ordering": ("-applied_at", "-application_id"),
                        "managed": False,
                        "constraints": [
                            models.UniqueConstraint(
                                fields=("candidate", "job", "attempt_number"),
                                name="uq_candidate_job_attempt",
                            )
                        ],
                    },
                ),
            ],
        ),
    ]
