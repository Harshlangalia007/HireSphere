"""Add nullable `last_login` column to `users` for Django authentication tracking."""

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=(
                "ALTER TABLE `users` "
                "ADD COLUMN IF NOT EXISTS `last_login` datetime NULL AFTER `password_hash`;"
            ),
            reverse_sql="ALTER TABLE `users` DROP COLUMN IF EXISTS `last_login`;",
        ),
    ]
