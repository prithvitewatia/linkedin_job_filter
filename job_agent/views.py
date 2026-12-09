from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from job_classifier.models import Classification
from job_ingestor.models import IngestionBatch, JobPost

from .models import InvalidStatusTransition, Tracking


def home(request):
    jobs = (
        Classification.objects.filter(is_hiring=True, is_relevant=True)
        .select_related("post", "post__tracking")
        .order_by("-post__created_at", "-confidence", "-post__id")
    )
    # A job with no tracking row is New.
    new = Q(post__tracking__isnull=True) | Q(post__tracking__status=Tracking.Status.NEW)
    stages = {
        "new": jobs.filter(new),
        "applying": jobs.filter(post__tracking__status=Tracking.Status.APPLYING),
        "applied": jobs.filter(post__tracking__status=Tracking.Status.APPLIED),
        "ignored": jobs.filter(post__tracking__status=Tracking.Status.IGNORED),
    }
    active_batch = IngestionBatch.objects.filter(
        status__in=[IngestionBatch.Status.PENDING, IngestionBatch.Status.PROCESSING]
    ).order_by("-uploaded_at").first()
    context = {f"{stage}_jobs": queryset for stage, queryset in stages.items()}
    context.update({f"{stage}_count": queryset.count() for stage, queryset in stages.items()})
    context["active_batch"] = active_batch
    return render(request, "job_agent/home.html", context)


def _transition(job_id, action):
    """Run a status transition on a locked tracking row.

    Returns ``(post, None)``, or ``(None, response)`` with a 409 when the job is
    not in a status the action can start from (for example a stale page or a
    double click).
    """
    try:
        with transaction.atomic():
            post = get_object_or_404(JobPost, pk=job_id)
            Tracking.objects.get_or_create(post=post)
            tracking = Tracking.objects.select_for_update().get(post=post)
            action(tracking)
    except InvalidStatusTransition as exc:
        return None, HttpResponse(str(exc), status=409, content_type="text/plain")
    return post, None


@require_POST
def apply_to_job(request, job_id):
    post, error = _transition(job_id, Tracking.start_application)
    if error:
        return error
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"url": post.open_url})
    return redirect(post.open_url)


@require_POST
def mark_job_applied(request, job_id):
    _, error = _transition(job_id, Tracking.mark_applied)
    return error or redirect("home")


@require_POST
def abandon_job_application(request, job_id):
    _, error = _transition(job_id, Tracking.abandon_application)
    return error or redirect("home")


@require_POST
def ignore_job(request, job_id):
    _, error = _transition(job_id, Tracking.ignore)
    return error or redirect("home")


@require_POST
def restore_job(request, job_id):
    _, error = _transition(job_id, Tracking.restore)
    return error or redirect("home")


@require_POST
def update_job_notes(request, job_id):
    post = get_object_or_404(JobPost, pk=job_id)
    Tracking.objects.update_or_create(
        post=post, defaults={"notes": request.POST.get("notes", "").strip()}
    )
    return redirect("home")
