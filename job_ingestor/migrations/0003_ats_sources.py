import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("job_ingestor", "0002_jobpost_tracking"),
    ]

    operations = [
        migrations.CreateModel(
            name="IngestionSource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=255)),
                ("provider", models.CharField(choices=[("greenhouse", "Greenhouse"), ("lever", "Lever"), ("lever_eu", "Lever (EU)"), ("ashby", "Ashby")], max_length=20)),
                ("board_slug", models.CharField(max_length=255)),
                ("is_active", models.BooleanField(default=True)),
                ("last_checked_at", models.DateTimeField(blank=True, null=True)),
                ("last_success_at", models.DateTimeField(blank=True, null=True)),
                ("last_error", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.AddConstraint(
            model_name="ingestionsource",
            constraint=models.UniqueConstraint(fields=("provider", "board_slug"), name="unique_ats_provider_board"),
        ),
        migrations.AddField(model_name="jobpost", name="title", field=models.CharField(blank=True, max_length=500)),
        migrations.AddField(model_name="jobpost", name="company", field=models.CharField(blank=True, max_length=255)),
        migrations.AddField(model_name="jobpost", name="location", field=models.CharField(blank=True, max_length=500)),
        migrations.AddField(model_name="jobpost", name="external_id", field=models.CharField(blank=True, max_length=255)),
        migrations.AddField(
            model_name="jobpost", name="source",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="job_posts", to="job_ingestor.ingestionsource"),
        ),
        migrations.AddField(model_name="jobpost", name="last_seen_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="jobpost", name="is_active", field=models.BooleanField(default=True)),
    ]
