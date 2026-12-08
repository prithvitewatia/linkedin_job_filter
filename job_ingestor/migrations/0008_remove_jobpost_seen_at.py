from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("job_ingestor", "0007_seen_jobs_to_new"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="jobpost",
            name="seen_at",
        ),
    ]
