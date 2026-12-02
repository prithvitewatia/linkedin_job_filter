from django.contrib import admin
from .models import IngestionBatch, JobPost


@admin.register(IngestionBatch)
class IngestionBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "total_posts", "processed_posts", "uploaded_at")
    readonly_fields = ("errors", "uploaded_at", "started_at", "completed_at")


@admin.register(JobPost)
class JobPostAdmin(admin.ModelAdmin):
    list_display = ("id", "url", "created_at")
    search_fields = ("url", "text")
