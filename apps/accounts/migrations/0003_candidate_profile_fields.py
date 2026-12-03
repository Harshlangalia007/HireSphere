"""State-only migration registering existing Candidate profile columns in Django."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_add_users_last_login"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[],
            state_operations=[
                migrations.AddField(
                    model_name="candidate",
                    name="location",
                    field=models.CharField(blank=True, max_length=150, null=True),
                ),
                migrations.AddField(
                    model_name="candidate",
                    name="phone",
                    field=models.CharField(blank=True, max_length=20, null=True),
                ),
                migrations.AddField(
                    model_name="candidate",
                    name="profile_summary",
                    field=models.TextField(blank=True, null=True),
                ),
                migrations.AddField(
                    model_name="candidate",
                    name="resume_url",
                    field=models.CharField(blank=True, max_length=500, null=True),
                ),
            ],
        ),
    ]
