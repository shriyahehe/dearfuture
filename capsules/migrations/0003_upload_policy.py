from django.db import migrations, models

def create_default_upload_policy(apps, schema_editor):
    UploadPolicy = apps.get_model("capsules", "UploadPolicy")
    UploadPolicy.objects.get_or_create(pk=1, defaults={"uploads_enabled": True})

class Migration(migrations.Migration):
    dependencies = [("capsules", "0002_memory_file_size")]
    operations = [
        migrations.CreateModel(
            name="UploadPolicy",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("uploads_enabled", models.BooleanField(default=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "file upload settings",
                "verbose_name_plural": "file upload settings",
            },
        ),
        migrations.RunPython(create_default_upload_policy, migrations.RunPython.noop),
    ]
