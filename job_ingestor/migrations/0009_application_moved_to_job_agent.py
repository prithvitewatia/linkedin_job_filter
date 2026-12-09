from django.db import migrations

OLD_APPLICATION_TABLE = "job_ingestor_application"


def drop_old_application_table(apps, schema_editor):
    """Drop the old table once job_agent 0003 has copied its rows.

    It may already be missing, for example on a database where it was dropped
    by hand.
    """
    connection = schema_editor.connection
    if OLD_APPLICATION_TABLE in connection.introspection.table_names():
        schema_editor.execute(f"DROP TABLE {schema_editor.quote_name(OLD_APPLICATION_TABLE)}")


class Migration(migrations.Migration):
    """Application now belongs to job_agent (see job_agent 0002 and 0003).

    Not reversible: the dropped table is not recreated.
    """

    dependencies = [
        ("job_ingestor", "0008_remove_jobpost_seen_at"),
        ("job_agent", "0003_copy_tracking_data"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunPython(drop_old_application_table)],
            state_operations=[migrations.DeleteModel(name="Application")],
        ),
    ]
