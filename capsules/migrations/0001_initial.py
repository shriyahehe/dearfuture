import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name="Capsule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=120)),
                ("recipient", models.CharField(blank=True, max_length=120)),
                ("message", models.TextField(blank=True)),
                ("opens_at", models.DateTimeField()),
                ("status", models.CharField(choices=[("draft", "Draft"), ("sealed", "Sealed")], default="draft", max_length=10)),
                ("sealed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("owner", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="capsules", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["opens_at", "-created_at"]},
        ),
        migrations.CreateModel(
            name="Memory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(choices=[("letter", "Letter"), ("note", "Note"), ("link", "Link"), ("photo", "Photo"), ("audio", "Audio")], default="note", max_length=10)),
                ("title", models.CharField(blank=True, max_length=120)),
                ("body", models.TextField(blank=True)),
                ("url", models.URLField(blank=True)),
                ("file", models.FileField(blank=True, upload_to="capsules.models.private_upload_path")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("capsule", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="memories", to="capsules.capsule")),
            ],
        ),
    ]
