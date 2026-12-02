from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("job_classifier", "0001_initial")]
    operations = [
        migrations.AddField("classification", "is_hiring", models.BooleanField(default=False)),
        migrations.AddField("classification", "is_relevant", models.BooleanField(default=False)),
        migrations.AddField("classification", "reason", models.TextField(blank=True)),
        migrations.AlterField("classification", "post", models.OneToOneField(on_delete=models.CASCADE, related_name="classification", to="job_ingestor.jobpost")),
    ]
