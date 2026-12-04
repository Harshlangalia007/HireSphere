"""Register unmanaged Feature 09 classification models in Django state."""

from decimal import Decimal

from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("jobs", "0002_external_aggregation_models"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS role_categories (
                        category_id BIGINT NOT NULL AUTO_INCREMENT,
                        category_name VARCHAR(150) NOT NULL,
                        description TEXT NULL,
                        PRIMARY KEY (category_id),
                        UNIQUE KEY uq_role_categories_name (category_name)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS keywords (
                        keyword_id BIGINT NOT NULL AUTO_INCREMENT,
                        keyword_text VARCHAR(150) NOT NULL,
                        PRIMARY KEY (keyword_id),
                        UNIQUE KEY uq_keywords_text (keyword_text)
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS category_keywords (
                        category_id BIGINT NOT NULL,
                        keyword_id BIGINT NOT NULL,
                        weight DECIMAL(5,2) NOT NULL DEFAULT 1.00,
                        PRIMARY KEY (category_id, keyword_id),
                        KEY idx_ck_keyword (keyword_id),
                        CONSTRAINT fk_ck_category FOREIGN KEY (category_id) REFERENCES role_categories (category_id) ON DELETE CASCADE,
                        CONSTRAINT fk_ck_keyword FOREIGN KEY (keyword_id) REFERENCES keywords (keyword_id) ON DELETE CASCADE
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS job_keywords (
                        job_id BIGINT NOT NULL,
                        keyword_id BIGINT NOT NULL,
                        title_match_count INT UNSIGNED NOT NULL DEFAULT 0,
                        description_match_count INT UNSIGNED NOT NULL DEFAULT 0,
                        PRIMARY KEY (job_id, keyword_id),
                        KEY idx_jk_keyword (keyword_id),
                        CONSTRAINT fk_jk_job FOREIGN KEY (job_id) REFERENCES jobs (job_id) ON DELETE CASCADE,
                        CONSTRAINT fk_jk_keyword FOREIGN KEY (keyword_id) REFERENCES keywords (keyword_id) ON DELETE CASCADE
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
                migrations.RunSQL(
                    sql="""
                    CREATE TABLE IF NOT EXISTS job_categories (
                        job_id BIGINT NOT NULL,
                        category_id BIGINT NOT NULL,
                        match_score DECIMAL(10,2) NOT NULL DEFAULT 0.00,
                        classified_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        PRIMARY KEY (job_id, category_id),
                        KEY idx_jc_category (category_id),
                        KEY idx_jc_score (match_score),
                        CONSTRAINT fk_jc_job FOREIGN KEY (job_id) REFERENCES jobs (job_id) ON DELETE CASCADE,
                        CONSTRAINT fk_jc_category FOREIGN KEY (category_id) REFERENCES role_categories (category_id) ON DELETE CASCADE
                    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
                    """,
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
            state_operations=[
                migrations.CreateModel(
                    name="RoleCategory",
                    fields=[
                        ("category_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("category_name", models.CharField(max_length=150, unique=True)),
                        ("description", models.TextField(blank=True, null=True)),
                    ],
                    options={
                        "verbose_name": "Role Category",
                        "verbose_name_plural": "Role Categories",
                        "db_table": "role_categories",
                        "ordering": ("category_name",),
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="Keyword",
                    fields=[
                        ("keyword_id", models.BigAutoField(primary_key=True, serialize=False)),
                        ("keyword_text", models.CharField(max_length=150, unique=True)),
                    ],
                    options={
                        "verbose_name": "Keyword",
                        "verbose_name_plural": "Keywords",
                        "db_table": "keywords",
                        "ordering": ("keyword_text",),
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="CategoryKeyword",
                    fields=[
                        (
                            "pk",
                            models.CompositePrimaryKey(
                                "category", "keyword", blank=True, editable=False, primary_key=True
                            ),
                        ),
                        (
                            "weight",
                            models.DecimalField(
                                decimal_places=2, default=Decimal("1.00"), max_digits=5
                            ),
                        ),
                        (
                            "category",
                            models.ForeignKey(
                                db_column="category_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="category_keywords",
                                to="jobs.rolecategory",
                            ),
                        ),
                        (
                            "keyword",
                            models.ForeignKey(
                                db_column="keyword_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="category_keywords",
                                to="jobs.keyword",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Category Keyword",
                        "verbose_name_plural": "Category Keywords",
                        "db_table": "category_keywords",
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="JobKeyword",
                    fields=[
                        (
                            "pk",
                            models.CompositePrimaryKey(
                                "job", "keyword", blank=True, editable=False, primary_key=True
                            ),
                        ),
                        ("title_match_count", models.PositiveIntegerField(default=0)),
                        ("description_match_count", models.PositiveIntegerField(default=0)),
                        (
                            "job",
                            models.ForeignKey(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="job_keywords",
                                to="jobs.job",
                            ),
                        ),
                        (
                            "keyword",
                            models.ForeignKey(
                                db_column="keyword_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="job_keywords",
                                to="jobs.keyword",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Job Keyword",
                        "verbose_name_plural": "Job Keywords",
                        "db_table": "job_keywords",
                        "managed": False,
                    },
                ),
                migrations.CreateModel(
                    name="JobCategory",
                    fields=[
                        (
                            "pk",
                            models.CompositePrimaryKey(
                                "job", "category", blank=True, editable=False, primary_key=True
                            ),
                        ),
                        (
                            "match_score",
                            models.DecimalField(
                                decimal_places=2, default=Decimal("0.00"), max_digits=10
                            ),
                        ),
                        (
                            "classified_at",
                            models.DateTimeField(default=django.utils.timezone.now),
                        ),
                        (
                            "category",
                            models.ForeignKey(
                                db_column="category_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="job_categories",
                                to="jobs.rolecategory",
                            ),
                        ),
                        (
                            "job",
                            models.ForeignKey(
                                db_column="job_id",
                                on_delete=django.db.models.deletion.CASCADE,
                                related_name="job_categories",
                                to="jobs.job",
                            ),
                        ),
                    ],
                    options={
                        "verbose_name": "Job Category",
                        "verbose_name_plural": "Job Categories",
                        "db_table": "job_categories",
                        "ordering": ("-match_score", "category__category_name"),
                        "managed": False,
                    },
                ),
            ],
        ),
    ]
