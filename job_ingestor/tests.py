from types import SimpleNamespace
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase

from job_classifier.models import Classification
from .models import IngestionBatch, JobPost
from .parser import normalize_linkedin_url, parse_posts
from .tasks import process_ingestion_batch


class ParsePostsTests(SimpleTestCase):
    def test_parse_multiple_posts_multiline(self):
        text = """https://www.linkedin.com/posts/example-1
---POST---
line one
line two
---END-POST---

https://www.linkedin.com/posts/example-2
---POST---
another post
---END-POST---
"""
        posts, issues = parse_posts(text)
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[0].text, "line one\nline two")
        self.assertEqual(issues, [])

    def test_missing_end_marker_reported(self):
        posts, issues = parse_posts("https://www.linkedin.com/posts/a\n---POST---\ntext")
        self.assertEqual(posts, [])
        self.assertIn("---END-POST---", issues[0].message)

    def test_empty_post_reported(self):
        posts, issues = parse_posts("https://www.linkedin.com/posts/a\n---POST---\n---END-POST---")
        self.assertEqual(posts, [])
        self.assertEqual(issues[0].message, "Post text is empty.")

    def test_url_tracking_removed(self):
        self.assertEqual(
            normalize_linkedin_url("https://www.linkedin.com/posts/a?tracking=1#x"),
            "https://www.linkedin.com/posts/a",
        )

    def test_non_post_url_rejected(self):
        with self.assertRaises(ValueError):
            normalize_linkedin_url("https://www.linkedin.com/in/person")

    def test_linkedin_short_post_url_is_accepted(self):
        self.assertEqual(
            normalize_linkedin_url("https://lnkd.in/p/g9pAPeg5"),
            "https://lnkd.in/p/g9pAPeg5",
        )
        self.assertEqual(
            normalize_linkedin_url("https://lnkd.in/p/gY4ne7Fk?trk=feed"),
            "https://lnkd.in/p/gY4ne7Fk",
        )

    def test_non_linkedin_short_url_rejected(self):
        with self.assertRaises(ValueError):
            normalize_linkedin_url("https://example.com/p/abc")


class ProcessBatchTests(TestCase):
    def create_batch(self, content):
        batch = IngestionBatch.objects.create()
        batch.file.save("upload.txt", ContentFile(content.encode()), save=True)
        return batch

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    @patch("job_ingestor.tasks.classify_post")
    def test_import_and_duplicate_skip(self, classify, redis_client):
        classify.return_value = SimpleNamespace(
            is_hiring=True, is_relevant=True, confidence=0.9,
            roles=["Backend Engineer"], reason="Hiring",
        )
        redis_client.return_value.set.return_value = True
        redis_client.return_value.eval.return_value = 1
        batch = self.create_batch("""https://www.linkedin.com/posts/a
---POST---
Post A
---END-POST---

https://www.linkedin.com/posts/a?tracking=dup
---POST---
Duplicate
---END-POST---
""")
        process_ingestion_batch.apply(args=[batch.pk], throw=True)
        batch.refresh_from_db()
        self.assertEqual(JobPost.objects.count(), 1)
        self.assertEqual(batch.imported_posts, 1)
        self.assertEqual(batch.duplicate_posts, 1)
        self.assertEqual(batch.status, IngestionBatch.Status.COMPLETED)

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    @patch("job_ingestor.tasks.classify_post")
    def test_classification_error_does_not_stop_batch(self, classify, redis_client):
        redis_client.return_value.set.return_value = True
        redis_client.return_value.eval.return_value = 1
        classify.side_effect = [
            RuntimeError("Ollama unavailable"),
            SimpleNamespace(
                is_hiring=True, is_relevant=True, confidence=0.8,
                roles=["Platform Engineer"], reason="Hiring",
            ),
        ]
        batch = self.create_batch("""https://www.linkedin.com/posts/a
---POST---
First post
---END-POST---

https://www.linkedin.com/posts/b
---POST---
Second post
---END-POST---
""")
        process_ingestion_batch.apply(args=[batch.pk], throw=True)
        batch.refresh_from_db()
        self.assertEqual(batch.processed_posts, 2)
        self.assertEqual(batch.imported_posts, 1)
        self.assertEqual(batch.error_count, 1)
        self.assertEqual(batch.status, IngestionBatch.Status.COMPLETED)


class DashboardViewTests(TestCase):
    def create_classification(self, url, confidence, relevant=True, hiring=True):
        post = JobPost.objects.create(url=url, text="Hiring a backend engineer.")
        return Classification.objects.create(
            post=post,
            is_hiring=hiring,
            is_relevant=relevant,
            confidence=confidence,
            roles=["Backend Engineer"],
            reason="Python and Django experience",
        )

    def test_home_groups_relevant_jobs_by_status_and_latest_first(self):
        older = self.create_classification("https://www.linkedin.com/posts/older", 0.99)
        newer = self.create_classification("https://www.linkedin.com/posts/newer", 0.65)
        self.create_classification("https://www.linkedin.com/posts/irrelevant", 0.99, relevant=False)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["new_jobs"]), [newer, older])
        self.assertContains(response, "Job tracker")
        self.assertContains(response, "New")
        self.assertContains(response, "Applying")
        self.assertContains(response, "Applied")
        self.assertContains(response, "Ignored")

    def test_apply_moves_job_to_applying_and_redirects_to_the_post(self):
        classification = self.create_classification("https://www.linkedin.com/posts/apply", 0.9)
        response = self.client.post(f"/ingest/jobs/{classification.post_id}/apply/")
        classification.post.refresh_from_db()
        self.assertEqual(classification.post.status, JobPost.Status.APPLYING)
        self.assertEqual(classification.post.applications.get().status, "opened")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], classification.post.url)

    def test_apply_opens_apply_url_when_the_post_has_one(self):
        classification = self.create_classification("https://boards.example/job/1", 0.9)
        classification.post.apply_url = "https://boards.example/job/1/apply"
        classification.post.save(update_fields=["apply_url"])
        response = self.client.post(f"/ingest/jobs/{classification.post_id}/apply/")
        self.assertEqual(response["Location"], "https://boards.example/job/1/apply")

    def test_marking_applying_job_as_applied(self):
        classification = self.create_classification("https://www.linkedin.com/posts/applied", 0.9)
        self.client.post(f"/ingest/jobs/{classification.post_id}/apply/")
        response = self.client.post(f"/ingest/jobs/{classification.post_id}/applied/")
        classification.post.refresh_from_db()
        self.assertEqual(classification.post.status, JobPost.Status.APPLIED)
        self.assertIsNotNone(classification.post.applied_at)
        self.assertEqual(classification.post.applications.get().status, "submitted")
        self.assertRedirects(response, "/")

    def test_marking_new_job_as_applied_is_rejected(self):
        classification = self.create_classification("https://www.linkedin.com/posts/new", 0.9)
        response = self.client.post(f"/ingest/jobs/{classification.post_id}/applied/")
        self.assertEqual(response.status_code, 409)

    def test_ignored_job_can_be_restored(self):
        classification = self.create_classification("https://www.linkedin.com/posts/ignore", 0.9)
        self.client.post(f"/ingest/jobs/{classification.post_id}/ignore/")
        classification.post.refresh_from_db()
        self.assertEqual(classification.post.status, JobPost.Status.IGNORED)
        self.client.post(f"/ingest/jobs/{classification.post_id}/restore/")
        classification.post.refresh_from_db()
        self.assertEqual(classification.post.status, JobPost.Status.NEW)

    def test_job_notes_can_be_saved(self):
        classification = self.create_classification("https://www.linkedin.com/posts/notes", 0.9)
        response = self.client.post(
            f"/ingest/jobs/{classification.post_id}/notes/",
            {"notes": "Follow up with recruiter next week"},
        )
        classification.post.refresh_from_db()
        self.assertEqual(classification.post.notes, "Follow up with recruiter next week")
        self.assertRedirects(response, "/")

    def test_home_tracks_active_batch_for_shortlist_refresh(self):
        batch = IngestionBatch.objects.create(
            status=IngestionBatch.Status.PROCESSING,
            total_posts=4,
            processed_posts=1,
        )
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["active_batch"], batch)
        self.assertContains(response, f"/ingest/batches/{batch.pk}/status/")

    def test_example_file_is_downloadable(self):
        response = self.client.get("/ingest/example.txt")
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertContains(response, "---POST---")

    def test_batch_status_endpoint_returns_progress(self):
        batch = IngestionBatch.objects.create(
            status=IngestionBatch.Status.PROCESSING,
            total_posts=5,
            processed_posts=2,
            imported_posts=1,
        )
        response = self.client.get(f"/ingest/batches/{batch.pk}/status/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["processed_posts"], 2)
        self.assertEqual(response.json()["status"], "processing")
