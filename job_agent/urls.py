from django.urls import path

from . import views

urlpatterns = [
    path("jobs/<int:job_id>/apply/", views.apply_to_job, name="job-apply"),
    path("jobs/<int:job_id>/applied/", views.mark_job_applied, name="job-mark-applied"),
    path("jobs/<int:job_id>/abandon/", views.abandon_job_application, name="job-abandon-apply"),
    path("jobs/<int:job_id>/ignore/", views.ignore_job, name="job-ignore"),
    path("jobs/<int:job_id>/restore/", views.restore_job, name="job-restore"),
    path("jobs/<int:job_id>/notes/", views.update_job_notes, name="job-update-notes"),
    path("assisted/claim/", views.claim_assisted_application, name="assisted-claim"),
    path(
        "assisted/applications/<int:application_id>/",
        views.assisted_application_status,
        name="assisted-application-status",
    ),
    path(
        "assisted/applications/<int:application_id>/submitted/",
        views.report_assisted_application_submitted,
        name="assisted-application-submitted",
    ),
    path(
        "assisted/applications/<int:application_id>/abort/",
        views.report_assisted_application_aborted,
        name="assisted-application-abort",
    ),
]
