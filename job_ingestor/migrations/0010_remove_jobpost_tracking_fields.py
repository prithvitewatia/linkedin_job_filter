from django.db import migrations


def copy_tracking_back(apps, schema_editor):
    """Reverse only: put status, notes and dates back on JobPost from Tracking."""
    JobPost = apps.get_model("job_ingestor", "JobPost")
    Tracking = apps.get_model("job_agent", "Tracking")
    for tracking in Tracking.objects.all():
        JobPost.objects.filter(pk=tracking.post_id).update(
            status=tracking.status, notes=tracking.notes,
            applied_at=tracking.applied_at, ignored_at=tracking.ignored_at,
        )


class Migration(migrations.Migration):
    """Status, notes and dates now live on job_agent.Tracking, copied there by
    job_agent 0003 before this runs."""

    dependencies = [
        ("job_ingestor", "0009_application_moved_to_job_agent"),
    ]

    operations = [
        # Listed first so that, when reversed, it runs after the columns are back.
        migrations.RunPython(migrations.RunPython.noop, copy_tracking_back),
        migrations.RemoveIndex(model_name="jobpost", name="jobpost_status_created_idx"),
        migrations.RemoveField(model_name="jobpost", name="status"),
        migrations.RemoveField(model_name="jobpost", name="notes"),
        migrations.RemoveField(model_name="jobpost", name="applied_at"),
        migrations.RemoveField(model_name="jobpost", name="ignored_at"),
    ]
