"""Register unmanaged Feature 08 aggregation models in Django state."""

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS job_sources (
                        source_id BIGINT NOT NULL AUTO_INCREMENT,
                        source_name VARCHAR(150) NOT NULL,
                        source_type ENUM('PUBLIC_API', 'PARTNER_API') NOT NULL,
                        base_url VARCHAR(500) NULL,
                        is_enabled TINYINT(1) NOT NULL DEFAULT 1,
                        last_fetch_at DATETIME NULL,
                        created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (source_id),
                        UNIQUE KEY uq_job_sources_name (source_name)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS external_jobs (
                        job_id BIGINT NOT NULL,
                        source_id BIGINT NOT NULL,
                        external_reference VARCHAR(255) NOT NULL,
                        original_url VARCHAR(1000) NOT NULL,
                        source_company_name VARCHAR(200) NULL,
                        source_posted_at DATETIME NULL,
                        fetched_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        last_seen_at DATETIME NULL,
                        raw_payload LONGTEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NULL CHECK (json_valid(raw_payload)),
                        PRIMARY KEY (job_id),
                        UNIQUE KEY uq_source_external_reference (source_id, external_reference),
                        KEY idx_external_source (source_id),
                        CONSTRAINT fk_external_jobs_job FOREIGN KEY (job_id) REFERENCES jobs (job_id) ON DELETE CASCADE,
                        CONSTRAINT fk_external_jobs_source FOREIGN KEY (source_id) REFERENCES job_sources (source_id) ON DELETE RESTRICT
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS fetch_logs (
                        fetch_log_id BIGINT NOT NULL AUTO_INCREMENT,
                        source_id BIGINT NOT NULL,
                        started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        completed_at DATETIME NULL,
                        jobs_fetched INT UNSIGNED NOT NULL DEFAULT 0,
                        jobs_added INT UNSIGNED NOT NULL DEFAULT 0,
                        jobs_updated INT UNSIGNED NOT NULL DEFAULT 0,
                        fetch_status ENUM('RUNNING', 'SUCCESS', 'PARTIAL_SUCCESS', 'FAILED') NOT NULL DEFAULT 'RUNNING',
                        error_summary TEXT NULL,
                        PRIMARY KEY (fetch_log_id),
                        KEY idx_fetch_logs_source_started (source_id, started_at),
                        CONSTRAINT fk_fetch_logs_source FOREIGN KEY (source_id) REFERENCES job_sources (source_id) ON DELETE CASCADE
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="JobSource",
                    fields=[
                        ("source_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("source_name", models.CharField(max_length=150, unique=True)),
                        (
                            "source_type",
                            models.CharField(
                                choices=[
                                    ("PUBLIC_API", "Public API"),
                                    ("PARTNER_API", "Partner API"),
                                ],
                                max_length=20,
                            ),
                        ),
                        ("base_url", models.CharField(blank=True, max_length=500, null=True)),
                        ("is_enabled", models.BooleanField(default=True)),
                        ("last_fetch_at", models.DateTimeField(blank=True, null=True)),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                    ],
                    options={
                        "verbose_name": "Job Source",
                        "verbose_name_plural": "Job Sources",
                        "db_table": "job_sources",
                        "ordering": ("source_name",),
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="ExternalJob",
                    fields=[
                        (
                            "job",
                            models.OneToOneField(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                primary_key=True,
                                related_name="external_detail",
                                serialize=False,
                                to="jobs.job",
                            ),
                        ),
                        ("external_reference", models.CharField(max_length=255)),
                        ("original_url", models.CharField(max_length=1000)),
                        (
                            "source_company_name",
                            models.CharField(blank=True, max_length=200, null=True),
                        ),
                        ("source_posted_at", models.DateTimeField(blank=True, null=True)),
                        ("fetched_at", models.DateTimeField(auto_now_add=True)),
                        ("last_seen_at", models.DateTimeField(blank=True, null=True)),
                        ("raw_payload", models.JSONField(blank=True, null=True)),
                        (
                            "source",
                            models.ForeignKey(
                                db_column="source_id",
                                on_delete=django.db.models.deletion.RESTRICT,
                                related_name="external_jobs",
                                to="jobs.jobsource",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "External Job",
                        "verbose_name_plural": "External Jobs",
                        "db_table": "external_jobs",
                        "managed": False,
                        "constraints": [
                            models.UniqueConstraint(
                                fields=("source", "external_reference"),
                                name="uq_source_external_reference",
                            )
                        ],
                    },
                ),
                migrations.CreateModel(
                    name="FetchLog",
                    fields=[
                        ("fetch_log_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("started_at", models.DateTimeField(auto_now_add=True)),
                        ("completed_at", models.DateTimeField(blank=True, null=True)),
                        ("jobs_fetched", models.PositiveIntegerField(default=0)),
                        ("jobs_added", models.PositiveIntegerField(default=0)),
                        ("jobs_updated", models.PositiveIntegerField(default=0)),
                        (
                            "fetch_status",
                            models.CharField(
                                choices=[
                                    ("RUNNING", "Running"),
                                    ("SUCCESS", "Success"),
                                    ("PARTIAL_SUCCESS", "Partial Success"),
                                    ("FAILED", "Failed"),
                                ],
                                default="RUNNING",
                                max_length=20,
                            ),
                        ),
                        ("error_summary", models.TextField(blank=True, null=True)),
                        (
                            "source",
                            models.ForeignKey(
                                db_column="source_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="fetch_logs",
                                to="jobs.jobsource",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Fetch Log",
                        "verbose_name_plural": "Fetch Logs",
                        "db_table": "fetch_logs",
                        "ordering": ("-started_at", "-fetch_log_id"),
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
