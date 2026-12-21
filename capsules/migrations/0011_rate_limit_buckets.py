from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("capsules", "0010_shared_rate_limit_cache"),
    ]

    operations = [
        migrations.CreateModel(
            name="RateLimitBucket",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("scope", models.CharField(max_length=64)),
                ("identity_hash", models.CharField(max_length=64)),
                ("count", models.PositiveIntegerField(default=0)),
                ("expires_at", models.DateTimeField(db_index=True)),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("scope", "identity_hash"), name="unique_rate_limit_scope_identity"),
                ],
                "indexes": [
                    models.Index(fields=["expires_at"], name="rate_limit_expiry_idx"),
                ],
            },
        ),
    ]
