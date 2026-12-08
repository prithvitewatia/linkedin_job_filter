import hashlib
import uuid
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import redis
from celery import shared_task
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from job_classifier.job_classifier import classify_post
from job_classifier.models import Classification
from .ats import fetch_jobs
from .models import IngestionBatch, IngestionSource, JobPost
from .parser import normalize_linkedin_url, parse_posts


def _record_error(batch, line, message, url=""):
    errors = list(batch.errors or [])
    errors.append({"line": line, "url": url, "message": str(message)[:1000]})
    batch.errors = errors
    batch.error_count = len(errors)


def _save_classification(post, result):
    Classification.objects.update_or_create(
        post=post,
        defaults={
            "is_hiring": result.is_hiring,
            "is_relevant": result.is_relevant,
            "confidence": result.confidence,
            "roles": result.roles,
            "reason": result.reason,
        },
    )


def _canonical_job_url(url):
    parts = urlsplit(url.strip())
    if parts.scheme.lower() != "https" or not parts.netloc:
        raise ValueError("Job URL must be an absolute HTTPS URL.")
    tracking = {"fbclid", "gclid", "ref", "source", "trk"}
    query = [
        (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in tracking
    ]
    return urlunsplit((
        "https", parts.netloc.lower(), parts.path.rstrip("/") or "/",
        urlencode(sorted(query)), "",
    ))


@shared_task
def classify_job_post(post_id):
    """Classify one persisted job independently of source polling."""
    client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    lock_key = f"roleradar:classify:{post_id}"
    lock_value = uuid.uuid4().hex
    acquired = bool(client.set(lock_key, lock_value, nx=True, ex=1800))
    if not acquired:
        return {"status": "already_processing", "post_id": post_id}
    try:
        post = JobPost.objects.get(pk=post_id)
        if Classification.objects.filter(post=post).exists():
            return {"status": "already_classified", "post_id": post_id}
        result = classify_post(post.text)
        _save_classification(post, result)
        return {"status": "classified", "post_id": post_id,
                "is_preferred": result.is_preferred}
    finally:
        client.eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end",
            1, lock_key, lock_value,
        )


@shared_task
def poll_ats_source(source_id):
    """Poll one configured ATS board, persist new jobs, and queue classification."""
    source = IngestionSource.objects.get(pk=source_id)
    if not source.is_active:
        return {"status": "inactive", "source_id": source_id}

    client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
    lock_key = f"roleradar:ats-poll:{source.pk}"
    lock_value = uuid.uuid4().hex
    acquired = bool(client.set(lock_key, lock_value, nx=True, ex=900))
    if not acquired:
        return {"status": "already_running", "source_id": source_id}

    created_count = 0
    updated_count = 0
    unchanged_count = 0
    queued_post_ids = set()
    try:
        source.last_checked_at = timezone.now()
        source.last_error = ""
        source.save(update_fields=["last_checked_at", "last_error", "updated_at"])

        jobs = fetch_jobs(source)
        # for all the ats providers
        for item in jobs:
            url = _canonical_job_url(item.url)
            apply_url = _canonical_job_url(item.apply_url)
            post = JobPost.objects.filter(url=url).first()
            if post is None and item.external_id:
                post = JobPost.objects.filter(
                    source=source, external_id=item.external_id
                ).first()

            if post is None:
                try:
                    with transaction.atomic():
                        post = JobPost.objects.create(
                            url=url,
                            apply_url=apply_url,
                            text=item.description,
                            title=item.title,
                            company=item.company,
                            location=item.location,
                            external_id=item.external_id,
                            source=source,
                            extra_info=item.extra_info,
                            last_seen_at=timezone.now(),
                        )
                    created_count += 1
                except IntegrityError:
                    post = JobPost.objects.filter(url=url).first()
                    if post is None:
                        raise
            else:
                description_changed = post.text != item.description
                fields = []
                for field, value in (
                    ("text", item.description),
                    ("title", item.title),
                    ("company", item.company),
                    ("location", item.location),
                    ("apply_url", apply_url),
                ):
                    if getattr(post, field) != value:
                        setattr(post, field, value)
                        fields.append(field)
                if post.source_id is None:
                    post.source = source
                    fields.append("source")
                if post.external_id != item.external_id and item.external_id:
                    post.external_id = item.external_id
                    fields.append("external_id")
                if post.url != url and not JobPost.objects.filter(url=url).exclude(pk=post.pk).exists():
                    post.url = url
                    fields.append("url")
                post.last_seen_at = timezone.now()
                post.is_active = True
                fields.extend(["last_seen_at", "is_active"])
                post.save(update_fields=list(dict.fromkeys(fields)))
                if description_changed:
                    Classification.objects.filter(post=post).delete()
                    updated_count += 1
                else:
                    unchanged_count += 1

            if post.pk not in queued_post_ids and not Classification.objects.filter(post=post).exists():
                classify_job_post.delay(post.pk)
                queued_post_ids.add(post.pk)

        source.last_success_at = timezone.now()
        source.last_error = ""
        source.save(update_fields=["last_success_at", "last_error", "updated_at"])
        return {
            "status": "completed",
            "source_id": source_id,
            "fetched": len(jobs),
            "created": created_count,
            "updated": updated_count,
            "unchanged": unchanged_count,
        }
    except Exception as exc:
        source.last_error = str(exc)[:4000]
        source.save(update_fields=["last_error", "updated_at"])
        raise
    finally:
        client.eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('del', KEYS[1]) else return 0 end",
            1, lock_key, lock_value,
        )


@shared_task
def schedule_ats_polling():
    """Fan out periodic polling to each active configured ATS source."""
    source_ids = list(
        IngestionSource.objects.filter(is_active=True).values_list("id", flat=True)
    )
    for source_id in source_ids:
        poll_ats_source.delay(source_id)
    return {"scheduled_sources": len(source_ids)}


@shared_task
def process_ingestion_batch(batch_id):
    batch = IngestionBatch.objects.get(pk=batch_id)
    if batch.status == IngestionBatch.Status.COMPLETED:
        return {"status": batch.status, "processed": batch.processed_posts}

    batch.status = IngestionBatch.Status.PROCESSING
    batch.started_at = batch.started_at or timezone.now()
    batch.save(update_fields=["status", "started_at"])
    try:
        raw = batch.file.read().decode("utf-8-sig")
        posts, issues = parse_posts(raw)
        batch.total_posts = len(posts)
        batch.errors = [{"line": e.line_number, "url": "", "message": e.message} for e in issues]
        batch.error_count = len(batch.errors)
        batch.save(update_fields=["total_posts", "errors", "error_count"])

        client = redis.Redis.from_url(settings.REDIS_URL, decode_responses=True)
        for item in posts:
            lock_key = ""
            lock_value = uuid.uuid4().hex
            acquired = False
            try:
                url = normalize_linkedin_url(item.url)
                lock_key = "jobfilter:ingest:" + hashlib.sha256(url.encode()).hexdigest()
                acquired = bool(client.set(lock_key, lock_value, nx=True, ex=180))
                if not acquired:
                    batch.duplicate_posts += 1
                    batch.processed_posts += 1
                    batch.save(update_fields=["duplicate_posts", "processed_posts"])
                    continue

                post = JobPost.objects.filter(url=url).first()
                if post and Classification.objects.filter(post=post).exists():
                    batch.duplicate_posts += 1
                    batch.processed_posts += 1
                    batch.save(update_fields=["duplicate_posts", "processed_posts"])
                    continue

                if post is None:
                    try:
                        with transaction.atomic():
                            post = JobPost.objects.create(url=url, text=item.text, source_batch=batch)
                    except IntegrityError:
                        post = JobPost.objects.filter(url=url).first()
                        if post is None:
                            raise

                try:
                    _save_classification(post, classify_post(post.text))
                    batch.imported_posts += 1
                except Exception as exc:
                    _record_error(batch, item.line_number, f"Classification failed: {exc}", url)

                batch.processed_posts += 1
                batch.save(update_fields=["processed_posts", "imported_posts", "errors", "error_count"])
            except Exception as exc:
                _record_error(batch, item.line_number, exc, item.url)
                batch.processed_posts += 1
                batch.save(update_fields=["processed_posts", "errors", "error_count"])
            finally:
                if acquired:
                    client.eval(
                        "if redis.call('get', KEYS[1]) == ARGV[1] then "
                        "return redis.call('del', KEYS[1]) else return 0 end",
                        1, lock_key, lock_value,
                    )

        batch.status = IngestionBatch.Status.COMPLETED
        batch.completed_at = timezone.now()
        batch.save(update_fields=["status", "completed_at", "errors", "error_count"])
        return {"status": batch.status, "processed": batch.processed_posts,
                "imported": batch.imported_posts, "duplicates": batch.duplicate_posts,
                "errors": batch.error_count}
    except Exception as exc:
        _record_error(batch, 0, f"Batch failed: {exc}")
        batch.status = IngestionBatch.Status.FAILED
        batch.completed_at = timezone.now()
        batch.save(update_fields=["status", "completed_at", "errors", "error_count"])
        raise
