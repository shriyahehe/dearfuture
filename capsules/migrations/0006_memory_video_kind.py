from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("capsules", "0005_merge_upload_policy_notification_heads")]

    operations = [
        migrations.AlterField(
            model_name="memory",
            name="kind",
            field=models.CharField(
                choices=[
                    ("letter", "Letter"),
                    ("note", "Note"),
                    ("link", "Link"),
                    ("photo", "Photo"),
                    ("audio", "Audio"),
                    ("video", "Video"),
                ],
                default="note",
                max_length=10,
            ),
        ),
    ]
