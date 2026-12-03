from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from job_classifier.models import Classification
from .forms import EXAMPLE_FILE, IngestionUploadForm
from .models import IngestionBatch, JobPost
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
            "seen_jobs": jobs.filter(post__status=JobPost.Status.SEEN),
            "applied_jobs": jobs.filter(post__status=JobPost.Status.APPLIED),
            "new_count": jobs.filter(post__status=JobPost.Status.NEW).count(),
            "seen_count": jobs.filter(post__status=JobPost.Status.SEEN).count(),
            "applied_count": jobs.filter(post__status=JobPost.Status.APPLIED).count(),
            "active_batch": active_batch,
        },
    )


@require_POST
def mark_job_seen(request, job_id):
    post = get_object_or_404(JobPost, pk=job_id)
    if post.status == JobPost.Status.NEW:
        post.status = JobPost.Status.SEEN
        post.seen_at = timezone.now()
        post.save(update_fields=["status", "seen_at"])
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"url": post.url})
    return redirect(post.url)


@require_POST
def mark_job_applied(request, job_id):
    post = get_object_or_404(JobPost, pk=job_id)
    if post.status != JobPost.Status.APPLIED:
        post.status = JobPost.Status.APPLIED
        post.applied_at = timezone.now()
        if post.seen_at is None:
            post.seen_at = post.applied_at
        post.save(update_fields=["status", "applied_at", "seen_at"])
    return redirect("home")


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
