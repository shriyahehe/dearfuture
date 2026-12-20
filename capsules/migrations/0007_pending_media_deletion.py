from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("capsules", "0006_memory_video_kind"),
    ]

    operations = [
        migrations.CreateModel(
            name="PendingMediaDeletion",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("file_name", models.CharField(max_length=1024, unique=True)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("last_error", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["created_at"]},
        ),
    ]
