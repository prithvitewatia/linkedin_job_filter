import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Create the Tracking and Application tables in this app.

    Application used to live in job_ingestor. Its rows are copied across by
    0003 and the old table is dropped by job_ingestor 0009.
    """

    dependencies = [
        ("job_agent", "0001_initial"),
        ("job_ingestor", "0008_remove_jobpost_seen_at"),
    ]

    operations = [
        migrations.CreateModel(
            name="Tracking",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("new", "New"), ("applying", "Applying"), ("applied", "Applied"), ("ignored", "Ignored")], default="new", max_length=12)),
                ("notes", models.TextField(blank=True)),
                ("applied_at", models.DateTimeField(blank=True, null=True)),
                ("ignored_at", models.DateTimeField(blank=True, null=True)),
                ("post", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="tracking", to="job_ingestor.jobpost")),
            ],
            options={
                "indexes": [models.Index(fields=["status"], name="tracking_status_idx")],
            },
        ),
        migrations.CreateModel(
            name="Application",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("mode", models.CharField(choices=[("manual", "Manual")], default="manual", max_length=16)),
                ("status", models.CharField(choices=[("opened", "Opened"), ("submitted", "Submitted"), ("aborted", "Aborted")], default="opened", max_length=16)),
                ("opened_at", models.DateTimeField(auto_now_add=True)),
                ("closed_at", models.DateTimeField(blank=True, null=True)),
                ("post", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="applications", to="job_ingestor.jobpost")),
            ],
            options={
                "ordering": ["-opened_at", "-id"],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("status", "opened")),
                        fields=("post",),
                        name="agent_one_open_application_per_post",
                    )
                ],
            },
        ),
    ]
