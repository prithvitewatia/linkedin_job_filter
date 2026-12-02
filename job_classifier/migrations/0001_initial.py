from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [("job_ingestor", "0001_initial")]
    operations = [
        migrations.CreateModel(name="Classification", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("is_hiring", models.BooleanField(default=False)),
            ("is_relevant", models.BooleanField(default=False)),
            ("confidence", models.FloatField(default=0)),
            ("roles", models.JSONField(default=list)),
            ("reason", models.TextField(blank=True)),
            ("post", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="classification", to="job_ingestor.jobpost")),
        ]),
    ]
