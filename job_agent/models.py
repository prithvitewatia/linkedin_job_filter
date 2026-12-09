from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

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
