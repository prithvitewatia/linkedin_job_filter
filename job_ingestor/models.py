from django.db import models
from django.utils import timezone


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
        APPLYING = "applying", "Applying"
        APPLIED = "applied", "Applied"
        IGNORED = "ignored", "Ignored"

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
    applied_at = models.DateTimeField(null=True, blank=True)
    ignored_at = models.DateTimeField(null=True, blank=True)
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

    @property
    def open_url(self):
        """Where Apply sends the user: the application form when the source
        provides one, otherwise the posting itself (for example LinkedIn)."""
        return self.apply_url or self.url

    def _require_status(self, *allowed):
        if self.status not in allowed:
            raise InvalidStatusTransition(
                f"Job {self.pk} is {self.status!r}, expected one of {sorted(allowed)}"
            )

    def _close_application(self, status):
        """Close this job's open application. It must exist."""
        application = self.applications.get(status=Application.Status.OPENED)
        application.status = status
        application.closed_at = timezone.now()
        application.save(update_fields=["status", "closed_at"])

    # Status transitions. Call inside ``transaction.atomic`` on a row locked with
    # ``select_for_update`` so two requests cannot both pass the status check.

    def start_application(self):
        self._require_status(self.Status.NEW)
        Application.objects.create(post=self, mode=Application.Mode.MANUAL)
        self.status = self.Status.APPLYING
        self.save(update_fields=["status"])

    def mark_applied(self):
        self._require_status(self.Status.APPLYING)
        self._close_application(Application.Status.SUBMITTED)
        self.status = self.Status.APPLIED
        self.applied_at = timezone.now()
        self.save(update_fields=["status", "applied_at"])

    def abandon_application(self):
        self._require_status(self.Status.APPLYING)
        self._close_application(Application.Status.ABORTED)
        self.status = self.Status.NEW
        self.save(update_fields=["status"])

    def ignore(self):
        self._require_status(self.Status.NEW)
        self.status = self.Status.IGNORED
        self.ignored_at = timezone.now()
        self.save(update_fields=["status", "ignored_at"])

    def restore(self):
        self._require_status(self.Status.IGNORED)
        self.status = self.Status.NEW
        self.ignored_at = None
        self.save(update_fields=["status", "ignored_at"])


class InvalidStatusTransition(Exception):
    """Raised when a job is not in a status the requested action starts from."""


class Application(models.Model):
    """One attempt to apply to a job. Manual attempts are confirmed by the user,
    because the app cannot observe a submit on a third-party site."""

    class Mode(models.TextChoices):
        MANUAL = "manual", "Manual"

    class Status(models.TextChoices):
        OPENED = "opened", "Opened"
        SUBMITTED = "submitted", "Submitted"
        ABORTED = "aborted", "Aborted"

    post = models.ForeignKey(JobPost, on_delete=models.CASCADE, related_name="applications")
    mode = models.CharField(max_length=16, choices=Mode.choices, default=Mode.MANUAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPENED)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["post"],
                condition=models.Q(status="opened"),
                name="one_open_application_per_post",
            )
        ]

    def __str__(self):
        return f"{self.post} ({self.get_status_display()})"
