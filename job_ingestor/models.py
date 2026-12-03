from django.db import models


class IngestionBatch(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    file = models.FileField(upload_to="ingestion_batches/%Y/%m/")
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    total_posts = models.PositiveIntegerField(default=0)
    processed_posts = models.PositiveIntegerField(default=0)
    imported_posts = models.PositiveIntegerField(default=0)
    duplicate_posts = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    errors = models.JSONField(default=list, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class JobPost(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        SEEN = "seen", "Seen"
        APPLIED = "applied", "Applied"

    url = models.URLField(max_length=2048, unique=True)
    text = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    source_batch = models.ForeignKey(
        IngestionBatch, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="job_posts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "-created_at"], name="jobpost_status_created_idx")]

    def __str__(self):
        return self.url
