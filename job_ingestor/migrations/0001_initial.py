from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(name="IngestionBatch", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("file", models.FileField(upload_to="ingestion_batches/%Y/%m/")),
            ("status", models.CharField(choices=[("pending", "Pending"), ("processing", "Processing"), ("completed", "Completed"), ("failed", "Failed")], default="pending", max_length=16)),
            ("total_posts", models.PositiveIntegerField(default=0)),
            ("processed_posts", models.PositiveIntegerField(default=0)),
            ("imported_posts", models.PositiveIntegerField(default=0)),
            ("duplicate_posts", models.PositiveIntegerField(default=0)),
            ("error_count", models.PositiveIntegerField(default=0)),
            ("errors", models.JSONField(blank=True, default=list)),
            ("uploaded_at", models.DateTimeField(auto_now_add=True)),
            ("started_at", models.DateTimeField(blank=True, null=True)),
            ("completed_at", models.DateTimeField(blank=True, null=True)),
        ]),
        migrations.CreateModel(name="JobPost", fields=[
            ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
            ("url", models.URLField(max_length=2048, unique=True)),
            ("text", models.TextField()),
            ("created_at", models.DateTimeField(auto_now_add=True)),
            ("source_batch", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="job_posts", to="job_ingestor.ingestionbatch")),
        ]),
    ]
