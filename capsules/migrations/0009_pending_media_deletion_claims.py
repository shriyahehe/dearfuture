from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("capsules", "0008_capsule_notification_outbox")]

    operations = [
        migrations.AddField(
            model_name="pendingmediadeletion",
            name="status",
            field=models.CharField(
                choices=[("pending", "Pending"), ("processing", "Processing")],
                db_index=True,
                default="pending",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="pendingmediadeletion",
            name="locked_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
