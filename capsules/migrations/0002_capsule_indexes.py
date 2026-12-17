from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("capsules", "0001_initial")]
    operations = [
        migrations.AlterField(model_name="capsule", name="opens_at", field=models.DateTimeField(db_index=True)),
        migrations.AlterField(model_name="capsule", name="status", field=models.CharField(choices=[("draft", "Draft"), ("sealed", "Sealed")], db_index=True, default="draft", max_length=10)),
    ]
