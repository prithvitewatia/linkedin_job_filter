from django.urls import path
from . import views

urlpatterns = [
    path("", views.upload_posts, name="ingestion-upload"),
    path("example.txt", views.download_example, name="ingestion-example"),
    path("batches/<int:batch_id>/", views.batch_detail, name="ingestion-batch-detail"),
    path("batches/<int:batch_id>/status/", views.batch_status, name="ingestion-batch-status"),
]
