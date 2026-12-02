import hashlib
import uuid

import redis
from celery import shared_task
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from job_classifier.job_classifier import classify_post
from job_classifier.models import Classification
from .models import IngestionBatch, JobPost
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
