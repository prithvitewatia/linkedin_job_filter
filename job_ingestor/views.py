from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from job_classifier.models import Classification
from .forms import EXAMPLE_FILE, IngestionUploadForm
from .models import IngestionBatch
from .tasks import process_ingestion_batch


def home(request):
    jobs = (
        Classification.objects.filter(is_hiring=True, is_relevant=True)
        .select_related("post")
        .order_by("-confidence", "-post__created_at")
    )
    active_batch = IngestionBatch.objects.filter(
        status__in=[IngestionBatch.Status.PENDING, IngestionBatch.Status.PROCESSING]
    ).order_by("-uploaded_at").first()
    return render(
        request,
        "job_ingestor/home.html",
        {"jobs": jobs, "job_count": jobs.count(), "active_batch": active_batch},
    )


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
