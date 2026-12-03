from django.contrib import admin, messages
from .models import IngestionBatch, IngestionSource, JobPost
from .tasks import poll_ats_source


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
    actions = ("poll_selected_sources",)

    @admin.action(description="Poll selected ATS sources now")
    def poll_selected_sources(self, request, queryset):
        count = 0
        for source in queryset.filter(is_active=True):
            poll_ats_source.delay(source.pk)
            count += 1
        self.message_user(
            request, f"Queued polling for {count} active source(s).",
            level=messages.SUCCESS,
        )


@admin.register(JobPost)
class JobPostAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "company", "source", "status", "is_active", "created_at")
    list_filter = ("status", "is_active", "source__provider")
    search_fields = ("title", "company", "url", "text")
