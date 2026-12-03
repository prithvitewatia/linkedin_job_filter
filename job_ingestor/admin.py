from django.contrib import admin
from .models import IngestionBatch, IngestionSource, JobPost


@admin.register(IngestionBatch)
class IngestionBatchAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "total_posts", "processed_posts", "uploaded_at")
    readonly_fields = ("errors", "uploaded_at", "started_at", "completed_at")


@admin.register(IngestionSource)
class IngestionSourceAdmin(admin.ModelAdmin):
    list_display = ("name", "provider", "board_slug", "is_active", "last_success_at")
    list_filter = ("provider", "is_active")
    search_fields = ("name", "board_slug")
    readonly_fields = ("last_checked_at", "last_success_at", "last_error")


@admin.register(JobPost)
class JobPostAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "company", "source", "status", "is_active", "created_at")
    list_filter = ("status", "is_active", "source__provider")
    search_fields = ("title", "company", "url", "text")
