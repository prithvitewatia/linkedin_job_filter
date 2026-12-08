from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.views.decorators.http import require_POST
from job_classifier.models import Classification
from .forms import EXAMPLE_FILE, IngestionUploadForm
from .models import IngestionBatch, InvalidStatusTransition, JobPost
from .tasks import process_ingestion_batch


def home(request):
    jobs = (
        Classification.objects.filter(is_hiring=True, is_relevant=True)
        .select_related("post")
        .order_by("-post__created_at", "-confidence", "-post__id")
    )
    active_batch = IngestionBatch.objects.filter(
        status__in=[IngestionBatch.Status.PENDING, IngestionBatch.Status.PROCESSING]
    ).order_by("-uploaded_at").first()
    return render(
        request,
        "job_ingestor/home.html",
        {
            "new_jobs": jobs.filter(post__status=JobPost.Status.NEW),
            "applying_jobs": jobs.filter(post__status=JobPost.Status.APPLYING),
            "applied_jobs": jobs.filter(post__status=JobPost.Status.APPLIED),
            "ignored_jobs": jobs.filter(post__status=JobPost.Status.IGNORED),
            "new_count": jobs.filter(post__status=JobPost.Status.NEW).count(),
            "applying_count": jobs.filter(post__status=JobPost.Status.APPLYING).count(),
            "applied_count": jobs.filter(post__status=JobPost.Status.APPLIED).count(),
            "ignored_count": jobs.filter(post__status=JobPost.Status.IGNORED).count(),
            "active_batch": active_batch,
        },
    )


def _transition(job_id, action):
    """Run a status transition on a locked row.

    Returns the post, or a 409 response when the job is not in a status the
    action can start from (for example a stale page or a double click).
    """
    try:
        with transaction.atomic():
            post = get_object_or_404(JobPost.objects.select_for_update(), pk=job_id)
            action(post)
    except InvalidStatusTransition as exc:
        return None, HttpResponse(str(exc), status=409, content_type="text/plain")
    return post, None


@require_POST
def apply_to_job(request, job_id):
    post, error = _transition(job_id, JobPost.start_application)
    if error:
        return error
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"url": post.open_url})
    return redirect(post.open_url)


@require_POST
def mark_job_applied(request, job_id):
    _, error = _transition(job_id, JobPost.mark_applied)
    return error or redirect("home")


@require_POST
def abandon_job_application(request, job_id):
    _, error = _transition(job_id, JobPost.abandon_application)
    return error or redirect("home")


@require_POST
def ignore_job(request, job_id):
    _, error = _transition(job_id, JobPost.ignore)
    return error or redirect("home")


@require_POST
def restore_job(request, job_id):
    _, error = _transition(job_id, JobPost.restore)
    return error or redirect("home")


@require_POST
def update_job_notes(request, job_id):
    post = get_object_or_404(JobPost, pk=job_id)
    post.notes = request.POST.get("notes", "").strip()
    post.save(update_fields=["notes"])
    return redirect("home")


def upload_posts(request):
    if request.method == "POST":
        form = IngestionUploadForm(request.POST, request.FILES)
        if form.is_valid():
            batch = IngestionBatch.objects.create(file=form.cleaned_data["file"])
            process_ingestion_batch.delay(batch.pk)
            return redirect("ingestion-batch-detail", batch_id=batch.pk)
    else:
        form = IngestionUploadForm()
    return render(request, "job_ingestor/upload.html", {"form": form})


def download_example(request):
    response = HttpResponse(EXAMPLE_FILE, content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="linkedin-posts-example.txt"'
    return response


def batch_detail(request, batch_id):
    batch = get_object_or_404(IngestionBatch, pk=batch_id)
    return render(
        request,
        "job_ingestor/batch_detail.html",
        {"batch": batch},
    )


def batch_status(request, batch_id):
    batch = get_object_or_404(IngestionBatch, pk=batch_id)
    return JsonResponse(
        {
            "status": batch.status,
            "total_posts": batch.total_posts,
            "processed_posts": batch.processed_posts,
            "imported_posts": batch.imported_posts,
            "duplicate_posts": batch.duplicate_posts,
            "error_count": batch.error_count,
        }
    )
