import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "linkedin_job_filter.settings")
app = Celery("linkedin_job_filter")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
