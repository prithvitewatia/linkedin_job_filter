from django.db import migrations


def seen_to_new(apps, schema_editor):
    """The Seen status is removed. Seen meant opened without a decision, so
    those jobs go back to New."""
    JobPost = apps.get_model("job_ingestor", "JobPost")
    JobPost.objects.filter(status="seen").update(status="new")


class Migration(migrations.Migration):

    dependencies = [
        ("job_ingestor", "0006_application_tracking"),
    ]

    operations = [
        # Not reversible in a meaningful way: which jobs were Seen is not kept.
        migrations.RunPython(seen_to_new, migrations.RunPython.noop),
    ]
