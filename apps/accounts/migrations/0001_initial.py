"""Initial accounts migration aligned with existing hiresphere `users` and `candidates` tables."""

from django.db import migrations, models
import django.db.models.deletion

import apps.accounts.managers


CREATE_USERS_SQL = """
CREATE TABLE IF NOT EXISTS `users` (
  `user_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `email` varchar(255) NOT NULL,
  `password_hash` varchar(255) NOT NULL,
  `account_role` enum('CANDIDATE','RECRUITER','ADMIN') NOT NULL,
  `account_status` enum('ACTIVE','SUSPENDED','PENDING') NOT NULL DEFAULT 'PENDING',
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`user_id`),
  UNIQUE KEY `email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_CANDIDATES_SQL = """
CREATE TABLE IF NOT EXISTS `candidates` (
  `candidate_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `user_id` bigint(20) NOT NULL,
  `full_name` varchar(150) NOT NULL,
  `phone` varchar(20) DEFAULT NULL,
  `location` varchar(150) DEFAULT NULL,
  `resume_url` varchar(500) DEFAULT NULL,
  `profile_summary` text DEFAULT NULL,
  PRIMARY KEY (`candidate_id`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `fk_candidate_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(sql=CREATE_USERS_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(sql=CREATE_CANDIDATES_SQL, reverse_sql=migrations.RunSQL.noop),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="User",
                    fields=[
                        ("user_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("email", models.EmailField(max_length=255, unique=True)),
                        ("password", models.CharField(db_column="password_hash", max_length=255)),
                        ("last_login", models.DateTimeField(blank=True, null=True)),
                        (
                            "account_role",
                            models.CharField(
                                choices=[
                                    ("CANDIDATE", "Candidate"),
                                    ("RECRUITER", "Recruiter"),
                                    ("ADMIN", "Admin"),
                                ],
                                max_length=20,
                            ),
                        ),
                        (
                            "account_status",
                            models.CharField(
                                choices=[
                                    ("ACTIVE", "Active"),
                                    ("SUSPENDED", "Suspended"),
                                    ("PENDING", "Pending"),
                                ],
                                default="PENDING",
                                max_length=20,
                            ),
                        ),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                    ],
                    options={
                        "verbose_name": "User",
                        "verbose_name_plural": "Users",
                        "db_table": "users",
                        "managed": False,
                    },
                    managers=[
                        ("objects", apps.accounts.managers.UserManager()),
                    ],
                ),
                migrations.CreateModel(
                    name="Candidate",
                    fields=[
                        ("candidate_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("full_name", models.CharField(max_length=150)),
                        (
                            "user",
                            models.OneToOneField(
                                db_column="user_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="candidate_profile",
                                to="accounts.user",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Candidate",
                        "verbose_name_plural": "Candidates",
                        "db_table": "candidates",
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
