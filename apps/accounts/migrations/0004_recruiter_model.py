"""Register unmanaged Recruiter model aligned with existing `recruiters` table."""

from django.db import migrations, models
import django.db.models.deletion


CREATE_RECRUITERS_SQL = """
CREATE TABLE IF NOT EXISTS `recruiters` (
  `recruiter_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `linkedin_member_id` varchar(150) DEFAULT NULL,
  `linkedin_status` enum('NOT_CONNECTED','CONNECTED','FAILED') NOT NULL DEFAULT 'NOT_CONNECTED',
  `approval_status` enum('PENDING','APPROVED','REJECTED') NOT NULL DEFAULT 'PENDING',
  `linkedin_connected_at` datetime DEFAULT NULL,
  PRIMARY KEY (`recruiter_id`),
  UNIQUE KEY `user_id` (`user_id`),
  UNIQUE KEY `linkedin_member_id` (`linkedin_member_id`),
  CONSTRAINT `fk_recruiter_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_candidate_profile_fields"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(sql=CREATE_RECRUITERS_SQL, reverse_sql=migrations.RunSQL.noop),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="Recruiter",
                    fields=[
                        ("recruiter_id", models.BigAutoField(primary_key=True, serialize=False)),
                        (
                            "linkedin_member_id",
                            models.CharField(blank=True, max_length=150, null=True, unique=True),
                        ),
                        (
                            "linkedin_status",
                            models.CharField(
                                choices=[
                                    ("NOT_CONNECTED", "Not Connected"),
                                    ("CONNECTED", "Connected"),
                                    ("FAILED", "Failed"),
                                ],
                                default="NOT_CONNECTED",
                                max_length=20,
                            ),
                        ),
                        (
                            "approval_status",
                            models.CharField(
                                choices=[
                                    ("PENDING", "Pending"),
                                    ("APPROVED", "Approved"),
                                    ("REJECTED", "Rejected"),
                                ],
                                default="PENDING",
                                max_length=20,
                            ),
                        ),
                        ("linkedin_connected_at", models.DateTimeField(blank=True, null=True)),
                        (
                            "user",
                            models.OneToOneField(
                                db_column="user_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="recruiter_profile",
                                to="accounts.user",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Recruiter",
                        "verbose_name_plural": "Recruiters",
                        "db_table": "recruiters",
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
