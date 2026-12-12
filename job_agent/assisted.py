"""Assisted apply: what the host observer needs from the app.

The observer (``scripts/apply_observer.py``) runs on the host, claims queued
applications and starts one Claude Code session per job with the prompt built
here. Paths in the prompt are relative to the project root, where the observer
starts the session, because the app itself may run in Docker.
"""
import hmac
import time
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse
from django.template.loader import render_to_string
from django.urls import reverse

from . import wakeup
from .background import load_background
from .models import Application, Resume

PROMPT_TEMPLATE = "job_agent/apply_prompt.txt"

# While waiting for a queued job, also check the database this often, in case a
# wake-up hint was lost (Redis restarted) or the job was queued without one.
FALLBACK_CHECK_SECONDS = 5


def require_observer_token(view):
    """Allow the request only with ``Authorization: Bearer <ASSISTED_APPLY_TOKEN>``."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        expected = settings.ASSISTED_APPLY_TOKEN
        if not expected:
            return HttpResponse(
                "ASSISTED_APPLY_TOKEN is not set on the server.",
                status=503, content_type="text/plain",
            )
        supplied = request.headers.get("Authorization", "")
        if not hmac.compare_digest(supplied, f"Bearer {expected}"):
            return HttpResponse("Invalid or missing token.", status=401, content_type="text/plain")
        return view(request, *args, **kwargs)

    return wrapped


def _project_relative(path) -> str:
    return str(Path(path).relative_to(settings.BASE_DIR))


def _load_answer_history() -> str:
    """The answers the owner gave in earlier applications. The file is created
    by the first session that needs it, so a missing file is an empty history."""
    path = Path(settings.QUESTION_ANSWER_HISTORY_PATH)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def build_apply_prompt(request, application: Application, resume: Resume) -> str:
    """Render the Claude Code prompt for one assisted application.

    The template puts everything that is the same for every job first and the
    job last, so the start of the prompt is identical between sessions and the
    model's prompt cache can reuse it.
    """
    post = application.post
    context = {
        "background": load_background(),
        "answer_history": _load_answer_history(),
        "history_path": _project_relative(settings.QUESTION_ANSWER_HISTORY_PATH),
        "post": post,
        "apply_url": post.open_url,
        "portal": post.source.get_provider_display() if post.source else "",
        "resume_path": _project_relative(resume.path),
        "background_path": _project_relative(settings.BACKGROUND_PATH),
        "submitted_url": request.build_absolute_uri(
            reverse("assisted-application-submitted", args=[application.pk])
        ),
        "abort_url": request.build_absolute_uri(
            reverse("assisted-application-abort", args=[application.pk])
        ),
    }
    return render_to_string(PROMPT_TEMPLATE, context)


def _claim_once():
    with transaction.atomic():
        return Application.claim_next_assisted()


def claim_next_waiting(wait_seconds: float):
    """Claim the next assisted application, waiting up to ``wait_seconds`` for
    one to be queued. Returns None if none arrived in time."""
    if wait_seconds <= 0:
        return _claim_once()
    deadline = time.monotonic() + wait_seconds
    with wakeup.subscribe() as listener:
        while True:
            application = _claim_once()
            remaining = deadline - time.monotonic()
            if application is not None or remaining <= 0:
                return application
            listener.wait(min(remaining, FALLBACK_CHECK_SECONDS))
