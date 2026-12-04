"""Initial jobs migration aligned with `jobs`, `internal_jobs`, and `job_status_history`."""

from django.db import migrations, models
import django.db.models.deletion


CREATE_JOBS_SQL = """
CREATE TABLE IF NOT EXISTS `jobs` (
  `job_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `title` varchar(255) NOT NULL,
  `description` text NOT NULL,
  `location` varchar(200) DEFAULT NULL,
  `job_type` enum('FULL_TIME','PART_TIME','CONTRACT','INTERNSHIP','REMOTE') NOT NULL,
  `experience_level` enum('ENTRY_LEVEL','JUNIOR','MID_LEVEL','SENIOR','EXPERIENCED') NOT NULL,
  `origin_type` enum('INTERNAL','EXTERNAL') NOT NULL,
  `status` enum('ACTIVE','CLOSED','EXPIRED','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  `posted_at` datetime DEFAULT NULL,
  `expires_at` datetime DEFAULT NULL,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`job_id`),
  KEY `idx_job_title` (`title`),
  KEY `idx_job_status` (`status`),
  KEY `idx_job_origin` (`origin_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_INTERNAL_JOBS_SQL = """
CREATE TABLE IF NOT EXISTS `internal_jobs` (
  `job_id` bigint(20) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `posted_by` bigint(20) NOT NULL,
  `closing_date` date DEFAULT NULL,
  `salary_min` decimal(12,2) DEFAULT NULL,
  `salary_max` decimal(12,2) DEFAULT NULL,
  PRIMARY KEY (`job_id`),
  KEY `idx_internal_company` (`company_id`),
  KEY `idx_internal_recruiter` (`posted_by`),
  CONSTRAINT `fk_internal_company` FOREIGN KEY (`company_id`) REFERENCES `companies` (`company_id`),
  CONSTRAINT `fk_internal_job` FOREIGN KEY (`job_id`) REFERENCES `jobs` (`job_id`),
  CONSTRAINT `fk_internal_recruiter` FOREIGN KEY (`posted_by`) REFERENCES `recruiters` (`recruiter_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_JOB_STATUS_HISTORY_SQL = """
CREATE TABLE IF NOT EXISTS `job_status_history` (
  `history_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `job_id` bigint(20) NOT NULL,
  `old_status` enum('ACTIVE','CLOSED','EXPIRED','INACTIVE') DEFAULT NULL,
  `new_status` enum('ACTIVE','CLOSED','EXPIRED','INACTIVE') NOT NULL,
  `changed_at` datetime NOT NULL DEFAULT current_timestamp(),
  `change_reason` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`history_id`),
  KEY `idx_history_job` (`job_id`),
  KEY `idx_history_changed` (`changed_at`),
  CONSTRAINT `fk_history_job` FOREIGN KEY (`job_id`) REFERENCES `jobs` (`job_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounts", "0004_recruiter_model"),
        ("companies", "0001_initial"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(sql=CREATE_JOBS_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(sql=CREATE_INTERNAL_JOBS_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(
                    sql=CREATE_JOB_STATUS_HISTORY_SQL, reverse_sql=migrations.RunSQL.noop
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="Job",
                    fields=[
                        ("job_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("title", models.CharField(max_length=255)),
                        ("description", models.TextField()),
                        ("location", models.CharField(blank=True, max_length=200, null=True)),
                        (
                            "job_type",
                            models.CharField(
                                choices=[
                                    ("FULL_TIME", "Full Time"),
                                    ("PART_TIME", "Part Time"),
                                    ("CONTRACT", "Contract"),
                                    ("INTERNSHIP", "Internship"),
                                    ("REMOTE", "Remote"),
                                ],
                                max_length=20,
                            ),
                        ),
                        (
                            "experience_level",
                            models.CharField(
                                choices=[
                                    ("ENTRY_LEVEL", "Entry Level"),
                                    ("JUNIOR", "Junior"),
                                    ("MID_LEVEL", "Mid Level"),
                                    ("SENIOR", "Senior"),
                                    ("EXPERIENCED", "Experienced"),
                                ],
                                max_length=20,
                            ),
                        ),
                        (
                            "origin_type",
                            models.CharField(
                                choices=[("INTERNAL", "Internal"), ("EXTERNAL", "External")],
                                max_length=20,
                            ),
                        ),
                        (
                            "status",
                            models.CharField(
                                choices=[
                                    ("ACTIVE", "Active"),
                                    ("CLOSED", "Closed"),
                                    ("EXPIRED", "Expired"),
                                    ("INACTIVE", "Inactive"),
                                ],
                                default="ACTIVE",
                                max_length=20,
                            ),
                        ),
                        ("posted_at", models.DateTimeField(blank=True, null=True)),
                        ("expires_at", models.DateTimeField(blank=True, null=True)),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                        ("updated_at", models.DateTimeField(auto_now=True)),
                    ],
                    options={
                        "verbose_name": "Job",
                        "verbose_name_plural": "Jobs",
                        "db_table": "jobs",
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="InternalJob",
                    fields=[
                        (
                            "job",
                            models.OneToOneField(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                primary_key=True,
                                related_name="internal_detail",
                                serialize=False,
                                to="jobs.job",
                            ),
                        ),
                        ("closing_date", models.DateField(blank=True, null=True)),
                        (
                            "salary_min",
                            models.DecimalField(
                                blank=True, decimal_places=2, max_digits=12, null=True
                            ),
                        ),
                        (
                            "salary_max",
                            models.DecimalField(
                                blank=True, decimal_places=2, max_digits=12, null=True
                            ),
                        ),
                        (
                            "company",
                            models.ForeignKey(
                                db_column="company_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="internal_jobs",
                                to="companies.company",
                            ),
                        ),
                        (
                            "posted_by",
                            models.ForeignKey(
                                db_column="posted_by",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="posted_internal_jobs",
                                to="accounts.recruiter",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Internal Job",
                        "verbose_name_plural": "Internal Jobs",
                        "db_table": "internal_jobs",
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="JobStatusHistory",
                    fields=[
                        ("history_id", models.BigAutoField(primary_key=True, serialize=False)),
                        (
                            "old_status",
                            models.CharField(
                                blank=True,
                                choices=[
                                    ("ACTIVE", "Active"),
                                    ("CLOSED", "Closed"),
                                    ("EXPIRED", "Expired"),
                                    ("INACTIVE", "Inactive"),
                                ],
                                max_length=20,
                                null=True,
                            ),
                        ),
                        (
                            "new_status",
                            models.CharField(
                                choices=[
                                    ("ACTIVE", "Active"),
                                    ("CLOSED", "Closed"),
                                    ("EXPIRED", "Expired"),
                                    ("INACTIVE", "Inactive"),
                                ],
                                max_length=20,
                            ),
                        ),
                        ("changed_at", models.DateTimeField(auto_now_add=True)),
                        ("change_reason", models.CharField(blank=True, max_length=255, null=True)),
                        (
                            "job",
                            models.ForeignKey(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="status_history",
                                to="jobs.job",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Job Status History",
                        "verbose_name_plural": "Job Status History",
                        "db_table": "job_status_history",
                        "ordering": ("-changed_at", "-history_id"),
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
