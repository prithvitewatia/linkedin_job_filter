from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from .forms import EXAMPLE_FILE, IngestionUploadForm
from .models import IngestionBatch
from .tasks import process_ingestion_batch


def upload_posts(request):
    if request.method == "POST":
        form = IngestionUploadForm(request.POST, request.FILES)
        if form.is_valid():
            batch = IngestionBatch.objects.create(file=form.cleaned_data["file"])
            process_ingestion_batch.delay(batch.pk)
            return redirect("ingestion-batch-detail", batch_id=batch.pk)
    else:
        form = IngestionUploadForm()
    return render(request, "job_ingestor/upload.html", {"form": form, "example_file": EXAMPLE_FILE})


def batch_detail(request, batch_id):
    batch = get_object_or_404(IngestionBatch, pk=batch_id)
    return render(request, "job_ingestor/batch_detail.html", {"batch": batch})
