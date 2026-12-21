from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [("capsules", "0007_pending_media_deletion")]

    operations = [
        migrations.CreateModel(
            name="CapsuleNotification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("notification_type", models.CharField(choices=[("opening_reminder", "Opening reminder"), ("capsule_ready", "Capsule ready")], max_length=32)),
                ("status", models.CharField(choices=[("pending", "Pending"), ("sending", "Sending"), ("sent", "Sent"), ("cancelled", "Cancelled")], db_index=True, default="pending", max_length=12)),
                ("attempts", models.PositiveIntegerField(default=0)),
                ("next_attempt_at", models.DateTimeField(db_index=True, default=django.utils.timezone.now)),
                ("locked_at", models.DateTimeField(blank=True, null=True)),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("last_error", models.CharField(blank=True, max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("capsule", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="notifications", to="capsules.capsule")),
            ],
            options={"ordering": ["created_at"]},
        ),
        migrations.AddConstraint(
            model_name="capsulenotification",
            constraint=models.UniqueConstraint(fields=("capsule", "notification_type"), name="unique_capsule_notification_type"),
        ),
        migrations.AddIndex(
            model_name="capsulenotification",
            index=models.Index(fields=["status", "next_attempt_at"], name="caps_notif_status_next_idx"),
        ),
    ]
