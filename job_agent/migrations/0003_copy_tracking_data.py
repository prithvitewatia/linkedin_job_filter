from django.db import migrations

OLD_APPLICATION_TABLE = "job_ingestor_application"


def copy_data(apps, schema_editor):
    """Fill Tracking and Application from the data job_ingestor used to hold."""
    _copy_tracking(apps)
    _copy_applications(apps, schema_editor)
    _repair_applying_without_application(apps)


def _copy_tracking(apps):
    """Copy each job's status, notes and dates from JobPost into Tracking.

    Jobs that are New with no notes need no row (no row means New).
    """
    JobPost = apps.get_model("job_ingestor", "JobPost")
    Tracking = apps.get_model("job_agent", "Tracking")
    posts = JobPost.objects.exclude(status="new") | JobPost.objects.exclude(notes="")
    Tracking.objects.bulk_create(
        [
            Tracking(
                post_id=post.pk, status=post.status, notes=post.notes,
                applied_at=post.applied_at, ignored_at=post.ignored_at,
            )
            for post in posts.distinct()
        ]
    )


def _copy_applications(apps, schema_editor):
    """Copy rows from the old job_ingestor table, keeping ids and timestamps.

    The old table may be missing, for example on a database where it was
    dropped by hand; there is then nothing to copy.
    """
    connection = schema_editor.connection
    if OLD_APPLICATION_TABLE not in connection.introspection.table_names():
        return
    quote = schema_editor.quote_name
    new_table = apps.get_model("job_agent", "Application")._meta.db_table
    columns = "id, post_id, mode, status, opened_at, closed_at"
    schema_editor.execute(
        f"INSERT INTO {quote(new_table)} ({columns}) "
        f"SELECT {columns} FROM {quote(OLD_APPLICATION_TABLE)} "
        f"WHERE post_id IN (SELECT id FROM {quote(apps.get_model('job_ingestor', 'JobPost')._meta.db_table)})"
    )


def _repair_applying_without_application(apps):
    """An Applying job must have an open application, or marking it applied
    fails. Open one for any Applying job that lost its application."""
    Tracking = apps.get_model("job_agent", "Tracking")
    Application = apps.get_model("job_agent", "Application")
    has_open = Application.objects.filter(status="opened").values("post_id")
    orphans = Tracking.objects.filter(status="applying").exclude(post_id__in=has_open)
    Application.objects.bulk_create(
        [Application(post_id=t.post_id, mode="manual", status="opened") for t in orphans]
    )


class Migration(migrations.Migration):

    dependencies = [
        ("job_agent", "0002_tracking_application"),
    ]

    operations = [
        # Reversing is blocked earlier: job_ingestor 0009 cannot be reversed. The
        # data is carried back by job_ingestor 0010 when that step is reversed.
        migrations.RunPython(copy_data, migrations.RunPython.noop),
    ]
