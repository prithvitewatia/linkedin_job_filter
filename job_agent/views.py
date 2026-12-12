from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST
from redis.exceptions import RedisError

from job_classifier.models import Classification
from job_ingestor.models import IngestionBatch, JobPost

from .assisted import build_apply_prompt, claim_next_waiting, require_observer_token
from .background import BackgroundDocumentError, load_background
from .models import Application, InvalidStatusTransition, Resume, Tracking

# The longest an observer's claim request may wait for a job to be queued.
MAX_CLAIM_WAIT_SECONDS = 30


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
    """Queue the job for the assisted apply observer."""
    try:
        _, error = _transition(job_id, Tracking.start_application)
    except RedisError as exc:
        # The job is committed as queued; only the wake-up of the observer failed.
        return HttpResponse(
            f"Job {job_id} is queued, but the apply observer could not be woken because "
            f"Redis is unavailable ({exc}). The job stays queued and is picked up "
            "once the observer is running and Redis is back.",
            status=503, content_type="text/plain",
        )
    # Land on the Applying tab so the click visibly did something.
    return error or redirect(f"{reverse('home')}#applying")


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


# Endpoints for the assisted apply observer and the Claude Code sessions it
# starts. They run outside a browser, so they authenticate with a token
# instead of a CSRF cookie.


def _requested_wait(request) -> float:
    """Seconds the observer is willing to wait for a job (``?wait=``, default 0)."""
    raw = request.GET.get("wait", "0")
    try:
        wait = float(raw)
    except ValueError:
        raise ValueError(f"wait must be a number of seconds, got {raw!r}.") from None
    if not 0 <= wait <= MAX_CLAIM_WAIT_SECONDS:
        raise ValueError(f"wait must be between 0 and {MAX_CLAIM_WAIT_SECONDS} seconds, got {raw!r}.")
    return wait


@csrf_exempt
@require_POST
@require_observer_token
def claim_assisted_application(request):
    """Claim the next assisted application, waiting up to ``?wait=`` seconds for
    one to be queued. 204 when none is waiting."""
    try:
        wait = _requested_wait(request)
    except ValueError as exc:
        return HttpResponse(str(exc), status=400, content_type="text/plain")
    try:
        resume = Resume.default()
    except Resume.DoesNotExist as exc:
        return HttpResponse(str(exc), status=409, content_type="text/plain")
    try:
        load_background()  # fail before claiming, so a broken file does not strand a job
    except BackgroundDocumentError as exc:
        return HttpResponse(str(exc), status=409, content_type="text/plain")
    try:
        application = claim_next_waiting(wait)
    except RedisError as exc:
        return HttpResponse(f"Redis is unavailable: {exc}", status=503, content_type="text/plain")
    if application is None:
        return HttpResponse(status=204)
    post = application.post
    return JsonResponse({
        "application_id": application.pk,
        "job_id": post.pk,
        "title": post.title,
        "company": post.company,
        "apply_url": post.open_url,
        "prompt": build_apply_prompt(request, application, resume),
    })


@require_GET
@require_observer_token
def assisted_application_status(request, application_id):
    application = get_object_or_404(Application, pk=application_id, mode=Application.Mode.ASSISTED)
    return JsonResponse({"application_id": application.pk, "status": application.status})


def _report_assisted_application(application_id, action):
    application = get_object_or_404(Application, pk=application_id, mode=Application.Mode.ASSISTED)
    if application.status != Application.Status.OPENED:
        return HttpResponse(
            f"Application {application.pk} is already {application.status}.",
            status=409, content_type="text/plain",
        )
    _, error = _transition(application.post_id, action)
    if error:
        return error
    application.refresh_from_db()
    return JsonResponse({"application_id": application.pk, "status": application.status})


@csrf_exempt
@require_POST
@require_observer_token
def report_assisted_application_submitted(request, application_id):
    return _report_assisted_application(application_id, Tracking.mark_applied)


@csrf_exempt
@require_POST
@require_observer_token
def report_assisted_application_aborted(request, application_id):
    return _report_assisted_application(application_id, Tracking.abandon_application)
