"""Register unmanaged Feature 11 `SavedJob` model in Django state and test DB."""

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_candidate_profile_fields"),
        ("jobs", "0003_classification_models"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS saved_jobs (
                        candidate_id BIGINT NOT NULL,
                        job_id BIGINT NOT NULL,
                        saved_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (candidate_id, job_id),
                        KEY idx_saved_job (job_id),
                        CONSTRAINT fk_saved_candidate FOREIGN KEY (candidate_id) REFERENCES candidates (candidate_id),
                        CONSTRAINT fk_saved_job FOREIGN KEY (job_id) REFERENCES jobs (job_id)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="SavedJob",
                    fields=[
                        (
                            "pk",
                            models.CompositePrimaryKey(
                                "candidate", "job", blank=True, editable=False, primary_key=True
                            ),
                        ),
                        ("saved_at", models.DateTimeField(default=django.utils.timezone.now)),
                        (
                            "candidate",
                            models.ForeignKey(
                                db_column="candidate_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="saved_jobs",
                                to="accounts.candidate",
                            ),
                        ),
                        (
                            "job",
                            models.ForeignKey(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="saved_by",
                                to="jobs.job",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Saved Job",
                        "verbose_name_plural": "Saved Jobs",
                        "db_table": "saved_jobs",
                        "ordering": ("-saved_at",),
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
