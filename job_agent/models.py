from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.utils import timezone

from . import wakeup
from .questions import classify_question, normalize_question


class ApplicantProfile(models.Model):
    """The user's own details, used to fill application forms. One row only."""

    SINGLETON_PK = 1

    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(
        max_length=32, help_text="Include the country code, for example +91 98765 43210."
    )
    location = models.CharField(max_length=200, help_text="Current city and country.")
    linkedin_url = models.URLField(blank=True)
    github_url = models.URLField(blank=True)
    portfolio_url = models.URLField(blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(pk=1), name="single_applicant_profile"
            )
        ]

    def save(self, *args, **kwargs):
        if self.pk is None:
            self.pk = self.SINGLETON_PK
        super().save(*args, **kwargs)

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    @classmethod
    def load(cls):
        try:
            return cls.objects.get(pk=cls.SINGLETON_PK)
        except cls.DoesNotExist:
            raise cls.DoesNotExist(
                "No applicant profile. Create one in the admin under Applicant profiles."
            ) from None

    def __str__(self):
        return self.full_name


class Resume(models.Model):
    """A resume PDF in ``settings.RESUMES_DIR``. Applications will reference one,
    so tailored resumes can be added later next to the default."""

    label = models.CharField(max_length=100, unique=True)
    file_name = models.CharField(
        max_length=255, help_text="PDF file name inside the resumes directory."
    )
    is_default = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="one_default_resume",
            )
        ]

    @property
    def path(self) -> Path:
        return Path(settings.RESUMES_DIR) / self.file_name

    def clean(self):
        base = Path(settings.RESUMES_DIR).resolve()
        path = self.path.resolve()
        if path.parent != base:
            raise ValidationError({"file_name": "Must be a file directly inside the resumes directory."})
        if path.suffix.lower() != ".pdf":
            raise ValidationError({"file_name": "Resume must be a PDF."})
        if not path.is_file():
            raise ValidationError({"file_name": f"File not found: {path}"})

    @transaction.atomic
    def save(self, *args, **kwargs):
        # Making a resume the default demotes the previous default.
        if self.is_default:
            Resume.objects.filter(is_default=True).exclude(pk=self.pk).update(is_default=False)
        super().save(*args, **kwargs)

    @classmethod
    def default(cls):
        try:
            return cls.objects.get(is_default=True)
        except cls.DoesNotExist:
            raise cls.DoesNotExist(
                "No default resume. Register one in the admin under Resumes."
            ) from None

    def __str__(self):
        return self.label


class SavedAnswer(models.Model):
    """A reusable answer, found again by the normalized form of the question."""

    question = models.TextField(help_text="The question as it appears on application forms.")
    key = models.CharField(max_length=500, unique=True, editable=False)
    answer = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.key = normalize_question(self.question)
        super().save(*args, **kwargs)

    @property
    def category(self):
        return classify_question(self.question).value

    def __str__(self):
        return self.question[:80]


class InvalidStatusTransition(Exception):
    """Raised when a job is not in a status the requested action starts from."""


class Tracking(models.Model):
    """Where a job stands for the user. A job with no row is New with no notes.

    Rows are created when the user first acts on a job or adds a note.
    """

    class Status(models.TextChoices):
        NEW = "new", "New"
        APPLYING = "applying", "Applying"
        APPLIED = "applied", "Applied"
        IGNORED = "ignored", "Ignored"

    post = models.OneToOneField(
        "job_ingestor.JobPost", on_delete=models.CASCADE, related_name="tracking"
    )
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)
    notes = models.TextField(blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    ignored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status"], name="tracking_status_idx")]

    def __str__(self):
        return f"{self.post} ({self.get_status_display()})"

    @property
    def open_application(self):
        """The application in progress, or None when there is none."""
        return self.post.applications.filter(status=Application.Status.OPENED).first()

    def _require_status(self, *allowed):
        if self.status not in allowed:
            raise InvalidStatusTransition(
                f"Job {self.post_id} is {self.status!r}, expected one of {sorted(allowed)}"
            )

    def _close_application(self, status):
        """Close this job's open application. It must exist."""
        application = Application.objects.get(post_id=self.post_id, status=Application.Status.OPENED)
        application.status = status
        application.closed_at = timezone.now()
        application.save(update_fields=["status", "closed_at"])

    # Status transitions. Call inside ``transaction.atomic`` on a row locked with
    # ``select_for_update`` so two requests cannot both pass the status check.

    def start_application(self):
        """Queue the job for the assisted apply observer (``scripts/apply_observer.py``)."""
        self._require_status(self.Status.NEW)
        Application.objects.create(post_id=self.post_id, mode=Application.Mode.ASSISTED)
        transaction.on_commit(wakeup.publish_queued)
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


class Application(models.Model):
    """One attempt to apply to a job. Every attempt is confirmed by the user,
    because the app cannot observe a submit on a third-party site.

    An assisted attempt is queued until the host observer claims it
    (``claimed_at``), and is filled by a Claude Code session until the user
    reports it submitted or aborted.
    """

    class Mode(models.TextChoices):
        MANUAL = "manual", "Manual"
        ASSISTED = "assisted", "Assisted"

    class Status(models.TextChoices):
        OPENED = "opened", "Opened"
        SUBMITTED = "submitted", "Submitted"
        ABORTED = "aborted", "Aborted"

    post = models.ForeignKey(
        "job_ingestor.JobPost", on_delete=models.CASCADE, related_name="applications"
    )
    mode = models.CharField(max_length=16, choices=Mode.choices, default=Mode.MANUAL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.OPENED)
    opened_at = models.DateTimeField(auto_now_add=True)
    claimed_at = models.DateTimeField(
        null=True, blank=True, help_text="When the assisted apply observer picked it up."
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["post"],
                condition=models.Q(status="opened"),
                name="agent_one_open_application_per_post",
            )
        ]

    def __str__(self):
        return f"{self.post} ({self.get_status_display()})"

    @classmethod
    def claim_next_assisted(cls):
        """Claim the next assisted application for the observer, or return None
        when none is waiting. One claimed earlier but never finished (the session
        was closed before the user reported it) comes first, so it is completed
        before new jobs. Call inside ``transaction.atomic``."""
        waiting = cls.objects.select_for_update().filter(
            mode=cls.Mode.ASSISTED, status=cls.Status.OPENED
        )
        application = (
            waiting.filter(claimed_at__isnull=False).order_by("claimed_at", "id").first()
            or waiting.order_by("opened_at", "id").first()
        )
        if application is not None and application.claimed_at is None:
            application.claimed_at = timezone.now()
            application.save(update_fields=["claimed_at"])
        return application
