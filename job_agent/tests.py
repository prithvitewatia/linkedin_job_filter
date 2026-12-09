from django.test import TestCase

from job_classifier.models import Classification
from job_ingestor.models import IngestionBatch, JobPost

from .models import Application, Tracking


class TrackerViewTests(TestCase):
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
        response = self.client.post(f"/agent/jobs/{classification.post_id}/apply/")
        self.assertEqual(Tracking.objects.get(post=classification.post).status, Tracking.Status.APPLYING)
        self.assertEqual(Application.objects.get(post=classification.post).status, "opened")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], classification.post.url)

    def test_apply_opens_apply_url_when_the_post_has_one(self):
        classification = self.create_classification("https://boards.example/job/1", 0.9)
        classification.post.apply_url = "https://boards.example/job/1/apply"
        classification.post.save(update_fields=["apply_url"])
        response = self.client.post(f"/agent/jobs/{classification.post_id}/apply/")
        self.assertEqual(response["Location"], "https://boards.example/job/1/apply")

    def test_marking_applying_job_as_applied(self):
        classification = self.create_classification("https://www.linkedin.com/posts/applied", 0.9)
        self.client.post(f"/agent/jobs/{classification.post_id}/apply/")
        response = self.client.post(f"/agent/jobs/{classification.post_id}/applied/")
        tracking = Tracking.objects.get(post=classification.post)
        self.assertEqual(tracking.status, Tracking.Status.APPLIED)
        self.assertIsNotNone(tracking.applied_at)
        self.assertEqual(Application.objects.get(post=classification.post).status, "submitted")
        self.assertRedirects(response, "/")

    def test_marking_new_job_as_applied_is_rejected(self):
        classification = self.create_classification("https://www.linkedin.com/posts/new", 0.9)
        response = self.client.post(f"/agent/jobs/{classification.post_id}/applied/")
        self.assertEqual(response.status_code, 409)

    def test_ignored_job_can_be_restored(self):
        classification = self.create_classification("https://www.linkedin.com/posts/ignore", 0.9)
        self.client.post(f"/agent/jobs/{classification.post_id}/ignore/")
        self.assertEqual(Tracking.objects.get(post=classification.post).status, Tracking.Status.IGNORED)
        self.client.post(f"/agent/jobs/{classification.post_id}/restore/")
        self.assertEqual(Tracking.objects.get(post=classification.post).status, Tracking.Status.NEW)

    def test_job_notes_can_be_saved(self):
        classification = self.create_classification("https://www.linkedin.com/posts/notes", 0.9)
        response = self.client.post(
            f"/agent/jobs/{classification.post_id}/notes/",
            {"notes": "Follow up with recruiter next week"},
        )
        self.assertEqual(Tracking.objects.get(post=classification.post).notes, "Follow up with recruiter next week")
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
