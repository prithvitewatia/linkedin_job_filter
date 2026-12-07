from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from job_classifier.models import Classification
from job_ingestor.ats import NormalizedJob, fetch_jobs, html_to_text
from job_ingestor.models import IngestionSource, JobPost
from job_ingestor.tasks import _canonical_job_url, poll_ats_source


class ATSAdapterTests(SimpleTestCase):
    @patch("job_ingestor.ats._fetch_json")
    def test_greenhouse_normalizes_job_description_and_metadata(self, fetch_json):
        fetch_json.return_value = {
            "jobs": [{
                "id": 123,
                "title": "Backend Engineer",
                "location": {"name": "Remote, India"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/123",
                "content": "<h2>About</h2><p>Build APIs</p>",
            }]
        }
        source = SimpleNamespace(
            provider="greenhouse", board_slug="acme", name="Acme"
        )
        jobs = fetch_jobs(source)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].external_id, "123")
        self.assertEqual(jobs[0].company, "Acme")
        self.assertEqual(jobs[0].location, "Remote, India")
        self.assertIn("Build APIs", jobs[0].description)

    @patch("job_ingestor.ats._fetch_json")
    def test_lever_normalizes_bare_array_response(self, fetch_json):
        fetch_json.return_value = [{
            "id": "abc",
            "text": "Platform Engineer",
            "categories": {"location": "Bengaluru"},
            "hostedUrl": "https://jobs.lever.co/acme/abc",
            "descriptionPlain": "Operate Kubernetes platforms",
        }]
        source = SimpleNamespace(provider="lever", board_slug="acme", name="Acme")
        jobs = fetch_jobs(source)
        self.assertEqual(jobs[0].title, "Platform Engineer")
        self.assertEqual(jobs[0].description, "Operate Kubernetes platforms")

    @patch("job_ingestor.ats._fetch_json")
    def test_ashby_skips_unlisted_jobs(self, fetch_json):
        fetch_json.return_value = {"jobs": [
            {
                "id": "1", "title": "Backend Engineer", "location": "Remote",
                "jobUrl": "https://jobs.ashbyhq.com/acme/1",
                "descriptionPlain": "Build backend services", "isListed": True,
            },
            {
                "id": "2", "title": "Private role", "location": "Remote",
                "jobUrl": "https://jobs.ashbyhq.com/acme/2",
                "descriptionPlain": "Not publicly listed", "isListed": False,
            },
        ]}
        source = SimpleNamespace(provider="ashby", board_slug="acme", name="Acme")
        jobs = fetch_jobs(source)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].external_id, "1")

    def test_html_to_text_removes_markup(self):
        self.assertIn("Build APIs", html_to_text("<p>Build APIs</p>"))

    def test_canonical_url_removes_tracking_parameters_and_fragment(self):
        self.assertEqual(
            _canonical_job_url("https://EXAMPLE.com/jobs/1/?utm_source=x&gh_jid=1#apply"),
            "https://example.com/jobs/1?gh_jid=1",
        )


class ATSPollingTests(TestCase):
    def setUp(self):
        self.source = IngestionSource.objects.create(
            name="Acme", provider=IngestionSource.Provider.GREENHOUSE,
            board_slug="acme",
        )
        self.job = NormalizedJob(
            external_id="123",
            title="Backend Engineer",
            company="Acme",
            location="Remote, India",
            url="https://jobs.example.com/backend?utm_source=feed",
            description="Build Python APIs and distributed services.",
        )

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    @patch("job_ingestor.tasks.classify_job_post.delay")
    @patch("job_ingestor.tasks.fetch_jobs")
    def test_poll_persists_new_job_and_queues_classification(
        self, fetch_jobs_mock, classify_delay, redis_factory
    ):
        fetch_jobs_mock.return_value = [self.job]
        redis_factory.return_value.set.return_value = True
        redis_factory.return_value.eval.return_value = 1

        result = poll_ats_source.apply(args=[self.source.pk], throw=True).get()

        self.assertEqual(result["created"], 1)
        self.assertEqual(JobPost.objects.count(), 1)
        post = JobPost.objects.get()
        self.assertEqual(post.title, "Backend Engineer")
        self.assertEqual(post.company, "Acme")
        self.assertEqual(post.source, self.source)
        self.assertEqual(post.url, "https://jobs.example.com/backend")
        classify_delay.assert_called_once_with(post.pk)
        self.source.refresh_from_db()
        self.assertIsNotNone(self.source.last_success_at)
        self.assertEqual(self.source.last_error, "")

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    @patch("job_ingestor.tasks.classify_job_post.delay")
    @patch("job_ingestor.tasks.fetch_jobs")
    def test_second_poll_deduplicates_same_job(
        self, fetch_jobs_mock, classify_delay, redis_factory
    ):
        fetch_jobs_mock.return_value = [self.job]
        redis_factory.return_value.set.return_value = True
        redis_factory.return_value.eval.return_value = 1

        poll_ats_source.apply(args=[self.source.pk], throw=True).get()
        result = poll_ats_source.apply(args=[self.source.pk], throw=True).get()

        self.assertEqual(result["created"], 0)
        self.assertEqual(result["unchanged"], 1)
        self.assertEqual(JobPost.objects.count(), 1)
        classify_delay.assert_called_once()

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    @patch("job_ingestor.tasks.classify_job_post.delay")
    @patch("job_ingestor.tasks.fetch_jobs")
    def test_changed_description_requeues_classification(
        self, fetch_jobs_mock, classify_delay, redis_factory
    ):
        fetch_jobs_mock.return_value = [self.job]
        redis_factory.return_value.set.return_value = True
        redis_factory.return_value.eval.return_value = 1
        poll_ats_source.apply(args=[self.source.pk], throw=True).get()
        post = JobPost.objects.get()
        Classification.objects.create(
            post=post, is_hiring=True, is_relevant=True,
            confidence=0.9, roles=["Backend Engineer"], reason="Hiring",
        )
        classify_delay.reset_mock()
        fetch_jobs_mock.return_value = [
            NormalizedJob(**{**self.job.__dict__, "description": "Build Django APIs."})
        ]

        result = poll_ats_source.apply(args=[self.source.pk], throw=True).get()

        self.assertEqual(result["updated"], 1)
        self.assertFalse(Classification.objects.filter(post=post).exists())
        classify_delay.assert_called_once_with(post.pk)

    @patch("job_ingestor.tasks.redis.Redis.from_url")
    def test_inactive_source_is_not_polled(self, redis_factory):
        self.source.is_active = False
        self.source.save(update_fields=["is_active"])
        result = poll_ats_source.apply(args=[self.source.pk], throw=True).get()
        self.assertEqual(result["status"], "inactive")
        redis_factory.assert_not_called()
