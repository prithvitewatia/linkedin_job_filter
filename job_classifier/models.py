from django.db import models


class Classification(models.Model):
    post = models.OneToOneField(
        "job_ingestor.JobPost", on_delete=models.CASCADE, related_name="classification"
    )
    is_hiring = models.BooleanField(default=False)
    is_relevant = models.BooleanField(default=False)
    confidence = models.FloatField(default=0)
    roles = models.JSONField(default=list)
    reason = models.TextField(blank=True)

    @property
    def is_preferred(self):
        return self.is_hiring and self.is_relevant
