from django.urls import path
from . import views

urlpatterns = [
    path("", views.upload_posts, name="ingestion-upload"),
    path("batches/<int:batch_id>/", views.batch_detail, name="ingestion-batch-detail"),
]
