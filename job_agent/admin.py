from django.contrib import admin

from .models import ApplicantProfile, Resume, SavedAnswer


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
