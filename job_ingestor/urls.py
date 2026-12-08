from django.urls import path
from . import views

urlpatterns = [
    path("", views.upload_posts, name="ingestion-upload"),
    path("example.txt", views.download_example, name="ingestion-example"),
    path("batches/<int:batch_id>/", views.batch_detail, name="ingestion-batch-detail"),
    path("batches/<int:batch_id>/status/", views.batch_status, name="ingestion-batch-status"),
    path("jobs/<int:job_id>/apply/", views.apply_to_job, name="job-apply"),
    path("jobs/<int:job_id>/applied/", views.mark_job_applied, name="job-mark-applied"),
    path("jobs/<int:job_id>/abandon/", views.abandon_job_application, name="job-abandon-apply"),
    path("jobs/<int:job_id>/ignore/", views.ignore_job, name="job-ignore"),
    path("jobs/<int:job_id>/restore/", views.restore_job, name="job-restore"),
    path("jobs/<int:job_id>/notes/", views.update_job_notes, name="job-update-notes"),
]
