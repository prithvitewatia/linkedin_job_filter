"""Opt-in integration tests that call a running local Ollama instance.

Run with:
    RUN_OLLAMA_TESTS=1 python -m unittest job_classifier.tests_live -v
"""

import os
import unittest

from job_classifier.job_classifier import classify_post


RUN_LIVE_TESTS = os.getenv("RUN_OLLAMA_TESTS") == "1"


@unittest.skipUnless(
    RUN_LIVE_TESTS,
    "Set RUN_OLLAMA_TESTS=1 to run local Ollama integration tests.",
)
class ClassifyPostLiveTests(unittest.TestCase):
    """Behavioral smoke tests; these intentionally exercise the real model."""

    CASES = [
        (
            "We are hiring a Backend Engineer with Python and Django experience. "
            "This is an open role. Apply through the link in the comments.",
            True,
        ),
        (
            "Referral request: our team has an open Platform Engineer role. "
            "The role involves Kubernetes, cloud infrastructure, and reliability. "
            "Please apply using the job link.",
            True,
        ),
        (
            "We had to lay off 80 engineers today. The tech job market is tough. "
            "Please support people affected.",
            False,
        ),
        (
            "Our company is hiring a Senior Account Executive. Apply using the link.",
            False,
        ),
        (
            "The Backend Engineer position has been filled. Thank you to everyone "
            "who referred candidates.",
            False,
        ),
        (
            "I am hiring 500 engineers for my imaginary company on Mars. "
            "Bring your own spaceship. This is a joke.",
            False,
        ),
    ]

    def test_posts_are_classified_as_preferred_or_not(self):
        for post, expected_preferred in self.CASES:
            with self.subTest(expected_preferred=expected_preferred, post=post[:60]):
                result = classify_post(post)
                self.assertEqual(
                    result.is_preferred,
                    expected_preferred,
                    msg=(
                        f"Expected is_preferred={expected_preferred}; "
                        f"got is_hiring={result.is_hiring}, "
                        f"is_relevant={result.is_relevant}, "
                        f"confidence={result.confidence}: {result.reason}"
                    ),
                )


if __name__ == "__main__":
    unittest.main()
