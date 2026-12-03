from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("job_ingestor", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="jobpost",
            name="status",
            field=models.CharField(
                choices=[("new", "New"), ("seen", "Seen"), ("applied", "Applied")],
                default="new",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="jobpost",
            name="notes",
            field=models.TextField(blank=True),
        ),
        migrations.AddField(
            model_name="jobpost",
            name="seen_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="jobpost",
            name="applied_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddIndex(
            model_name="jobpost",
            index=models.Index(fields=["status", "-created_at"], name="jobpost_status_created_idx"),
        ),
    ]
}
