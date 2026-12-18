from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("capsules", "0003_alter_memory_options_alter_memory_file")]
    operations = [
        migrations.AddField(
            model_name="capsule",
            name="opening_reminder_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="capsule",
            name="opened_notification_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
