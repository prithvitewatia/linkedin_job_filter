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


class IngestionSource(models.Model):
    class Provider(models.TextChoices):
        GREENHOUSE = "greenhouse", "Greenhouse"
        LEVER = "lever", "Lever"
        LEVER_EU = "lever_eu", "Lever (EU)"
        ASHBY = "ashby", "Ashby"

    name = models.CharField(max_length=255)
    provider = models.CharField(max_length=20, choices=Provider.choices)
    board_slug = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    extra_filter_fields = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "board_slug"], name="unique_ats_provider_board"
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.get_provider_display()})"


class JobPost(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "New"
        SEEN = "seen", "Seen"
        APPLIED = "applied", "Applied"

    url = models.URLField(max_length=2048, unique=True)
    # Where the application form is reached. Blank for posts without one
    # (for example uploaded LinkedIn posts).
    apply_url = models.URLField(max_length=2048, blank=True)
    text = models.TextField()
    title = models.CharField(max_length=500, blank=True)
    company = models.CharField(max_length=255, blank=True)
    location = models.CharField(max_length=500, blank=True)
    external_id = models.CharField(max_length=255, blank=True)
    source = models.ForeignKey(
        IngestionSource, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="job_posts",
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True)
    seen_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    source_batch = models.ForeignKey(
        IngestionBatch, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="job_posts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    extra_info = models.JSONField(
        default=dict,
        blank=True,
        db_comment="Contains extra information like salary, location,"
                   " work setting like remote or in office, etc."
                   " if present in the job description")

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["status", "-created_at"], name="jobpost_status_created_idx")]

    def __str__(self):
        return self.title or self.url
