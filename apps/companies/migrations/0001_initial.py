"""Initial companies migration aligned with `companies` and `recruiter_employments`."""

from django.db import migrations, models
import django.db.models.deletion


CREATE_COMPANIES_SQL = """
CREATE TABLE IF NOT EXISTS `companies` (
  `company_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `company_name` varchar(200) NOT NULL,
  `industry` varchar(100) DEFAULT NULL,
  `location` varchar(150) DEFAULT NULL,
  `website` varchar(255) DEFAULT NULL,
  `company_status` enum('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`company_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_RECRUITER_EMPLOYMENTS_SQL = """
CREATE TABLE IF NOT EXISTS `recruiter_employments` (
  `employment_id` bigint(20) NOT NULL AUTO_INCREMENT,
  `recruiter_id` bigint(20) NOT NULL,
  `company_id` bigint(20) NOT NULL,
  `employer_name` varchar(200) DEFAULT NULL,
  `verification_method` enum('LINKEDIN','MANUAL') NOT NULL,
  `verification_status` enum('PENDING','VERIFIED','REJECTED') NOT NULL DEFAULT 'PENDING',
  `verified_at` datetime DEFAULT NULL,
  `checked_at` datetime DEFAULT NULL,
  PRIMARY KEY (`employment_id`),
  UNIQUE KEY `uq_recruiter_company` (`recruiter_id`,`company_id`),
  KEY `fk_employment_company` (`company_id`),
  CONSTRAINT `fk_employment_company` FOREIGN KEY (`company_id`) REFERENCES `companies` (`company_id`),
  CONSTRAINT `fk_employment_recruiter` FOREIGN KEY (`recruiter_id`) REFERENCES `recruiters` (`recruiter_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounts", "0004_recruiter_model"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(sql=CREATE_COMPANIES_SQL, reverse_sql=migrations.RunSQL.noop),
                migrations.RunSQL(
                    sql=CREATE_RECRUITER_EMPLOYMENTS_SQL,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="Company",
                    fields=[
                        ("company_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("company_name", models.CharField(max_length=200)),
                        ("industry", models.CharField(blank=True, max_length=100, null=True)),
                        ("location", models.CharField(blank=True, max_length=150, null=True)),
                        ("website", models.CharField(blank=True, max_length=255, null=True)),
                        (
                            "company_status",
                            models.CharField(
                                choices=[("ACTIVE", "Active"), ("INACTIVE", "Inactive")],
                                default="ACTIVE",
                                max_length=20,
                            ),
                        ),
                        ("created_at", models.DateTimeField(auto_now_add=True)),
                    ],
                    options={
                        "verbose_name": "Company",
                        "verbose_name_plural": "Companies",
                        "db_table": "companies",
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="RecruiterEmployment",
                    fields=[
                        ("employment_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("employer_name", models.CharField(blank=True, max_length=200, null=True)),
                        (
                            "verification_method",
                            models.CharField(
                                choices=[("LINKEDIN", "LinkedIn"), ("MANUAL", "Manual")],
                                default="MANUAL",
                                max_length=20,
                            ),
                        ),
                        (
                            "verification_status",
                            models.CharField(
                                choices=[
                                    ("PENDING", "Pending"),
                                    ("VERIFIED", "Verified"),
                                    ("REJECTED", "Rejected"),
                                ],
                                default="PENDING",
                                max_length=20,
                            ),
                        ),
                        ("verified_at", models.DateTimeField(blank=True, null=True)),
                        ("checked_at", models.DateTimeField(blank=True, null=True)),
                        (
                            "company",
                            models.ForeignKey(
                                db_column="company_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="recruiter_employments",
                                to="companies.company",
                            ),
                        ),
                        (
                            "recruiter",
                            models.ForeignKey(
                                db_column="recruiter_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="employments",
                                to="accounts.recruiter",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Recruiter Employment",
                        "verbose_name_plural": "Recruiter Employments",
                        "db_table": "recruiter_employments",
                        "managed": False,
                    },
                ),
                migrations.AddConstraint(
                    model_name="recruiteremployment",
                    constraint=models.UniqueConstraint(
                        fields=("recruiter", "company"),
                        name="uq_recruiter_company",
                    ),
                ),
            ],
        ),
    ]
