from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("capsules", "0009_pending_media_deletion_claims"),
    ]

    operations = [
        migrations.CreateModel(
            name="SharedCacheEntry",
            fields=[
                ("cache_key", models.CharField(max_length=255, primary_key=True, serialize=False)),
                ("value", models.TextField()),
                ("expires", models.DateTimeField(db_index=True)),
            ],
            options={
                "verbose_name": "shared cache entry",
                "verbose_name_plural": "shared cache entries",
                "db_table": "django_cache",
            },
        ),
    ]
