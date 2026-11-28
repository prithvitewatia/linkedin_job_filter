from django.db import models

# Create your models here.
class Classification(models.Model):
  post = models.OneToOneField(
    "job_ingestor.JobPost",
    on_delete=models.CASCADE,
  )

  confidence = models.FloatField(default=0)
  roles = models.JSONField(default=list)