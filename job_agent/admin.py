from django.contrib import admin

from .models import Application, ApplicantProfile, Resume, SavedAnswer, Tracking


@admin.register(ApplicantProfile)
class ApplicantProfileAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "phone", "location")

    def has_add_permission(self, request):
        return not ApplicantProfile.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ("label", "file_name", "is_default")


@admin.register(SavedAnswer)
class SavedAnswerAdmin(admin.ModelAdmin):
    list_display = ("question", "category", "updated_at")
    search_fields = ("question", "answer")
    readonly_fields = ("key", "category", "updated_at")

    @admin.display(description="Category")
    def category(self, obj):
        # An unsaved row on the "add" page has no question yet.
        return obj.category if obj and obj.question else "-"


@admin.register(Tracking)
class TrackingAdmin(admin.ModelAdmin):
    list_display = ("post", "status", "applied_at", "ignored_at")
    list_filter = ("status",)
    search_fields = ("post__title", "post__company", "notes")
    raw_id_fields = ("post",)


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("post", "mode", "status", "opened_at", "closed_at")
    list_filter = ("mode", "status")
    raw_id_fields = ("post",)
