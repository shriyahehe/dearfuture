from django.db import migrations, models

def backfill_file_sizes(apps, schema_editor):
    Memory = apps.get_model("capsules", "Memory")
    for memory in Memory.objects.exclude(file="").iterator():
        try:
            memory.file_size = memory.file.storage.size(memory.file.name)
            memory.save(update_fields=["file_size"])
        except (OSError, ValueError):
            continue

class Migration(migrations.Migration):
    dependencies = [("capsules", "0001_initial")]
    operations = [
        migrations.AddField(
            model_name="memory",
            name="file_size",
            field=models.PositiveBigIntegerField(default=0, editable=False),
        ),
        migrations.RunPython(backfill_file_sizes, migrations.RunPython.noop),
    ]
