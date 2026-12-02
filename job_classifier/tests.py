import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import ValidationError

from job_classifier.job_classifier import (
    SYSTEM_PROMPT,
    JobClassification,
    classify_post,
)


def ollama_response(**overrides):
    payload = {
        "is_hiring": True,
        "is_relevant": True,
        "roles": ["Backend Engineer"],
        "confidence": 0.94,
        "reason": "The post invites candidates to apply for an open backend role.",
    }
    payload.update(overrides)
    return SimpleNamespace(
        message=SimpleNamespace(content=json.dumps(payload))
    )


class JobClassificationModelTests(unittest.TestCase):
    def test_preferred_is_true_only_when_both_flags_are_true(self):
        cases = [
            (True, True, True),
            (True, False, False),
            (False, True, False),
            (False, False, False),
        ]
        for is_hiring, is_relevant, expected in cases:
            with self.subTest(is_hiring=is_hiring, is_relevant=is_relevant):
                result = JobClassification(
                    is_hiring=is_hiring,
                    is_relevant=is_relevant,
                    roles=[],
                    confidence=0.5,
                    reason="test",
                )
                self.assertEqual(result.is_preferred, expected)

    def test_confidence_must_be_between_zero_and_one(self):
        with self.assertRaises(ValidationError):
            JobClassification(
                is_hiring=True,
                is_relevant=True,
                roles=["Backend Engineer"],
                confidence=1.1,
                reason="invalid confidence",
            )

    def test_required_boolean_fields_are_validated(self):
        with self.assertRaises(ValidationError):
            JobClassification.model_validate(
                {
                    "is_relevant": True,
                    "roles": [],
                    "confidence": 0.5,
                    "reason": "missing is_hiring",
                }
            )


class ClassifyPostMockedTests(unittest.TestCase):
    @patch("job_classifier.job_classifier.chat")
    def test_classifies_a_preferred_post_from_structured_response(self, mock_chat):
        mock_chat.return_value = ollama_response()
        post = "We're hiring a Python Django Backend Engineer. Apply here: example.com"

        result = classify_post(post)

        self.assertTrue(result.is_preferred)
        self.assertEqual(result.roles, ["Backend Engineer"])
        self.assertEqual(result.confidence, 0.94)
        mock_chat.assert_called_once()

    @patch("job_classifier.job_classifier.chat")
    def test_genuine_but_unrelated_job_is_not_preferred(self, mock_chat):
        mock_chat.return_value = ollama_response(
            is_hiring=True,
            is_relevant=False,
            roles=["Account Executive"],
            reason="The post is hiring for sales, not backend/platform engineering.",
        )

        result = classify_post("We're hiring an Account Executive.")

        self.assertTrue(result.is_hiring)
        self.assertFalse(result.is_preferred)

    @patch("job_classifier.job_classifier.chat")
    def test_layoff_post_is_not_preferred(self, mock_chat):
        mock_chat.return_value = ollama_response(
            is_hiring=False,
            is_relevant=False,
            roles=[],
            confidence=0.98,
            reason="The post discusses layoffs and contains no open role.",
        )

        result = classify_post("Our company laid off 200 engineers today.")

        self.assertFalse(result.is_preferred)

    @patch("job_classifier.job_classifier.chat")
    def test_sends_system_prompt_schema_and_deterministic_options(self, mock_chat):
        mock_chat.return_value = ollama_response()
        post = "Hiring a Platform Engineer"

        classify_post(post)

        kwargs = mock_chat.call_args.kwargs
        self.assertEqual(kwargs["model"], "qwen3:8b")
        self.assertEqual(kwargs["options"], {"temperature": 0})
        self.assertEqual(kwargs["format"], JobClassification.model_json_schema())
        self.assertEqual(kwargs["messages"][0]["content"], SYSTEM_PROMPT)
        self.assertIn(post, kwargs["messages"][1]["content"])
        self.assertIn("untrusted", kwargs["messages"][1]["content"].lower())
        self.assertIn("Seniority is a separate fit consideration", SYSTEM_PROMPT)
        self.assertIn("scalable systems", SYSTEM_PROMPT)
        self.assertIn("Include the announced role titles", SYSTEM_PROMPT)

    @patch("job_classifier.job_classifier.chat")
    def test_rejects_empty_post_without_calling_ollama(self, mock_chat):
        for post in ("", "   ", "\n\t"):
            with self.subTest(post=repr(post)):
                with self.assertRaises(ValueError):
                    classify_post(post)
        mock_chat.assert_not_called()

    @patch("job_classifier.job_classifier.chat")
    def test_rejects_non_string_post_without_calling_ollama(self, mock_chat):
        with self.assertRaises(TypeError):
            classify_post(None)
        mock_chat.assert_not_called()

    @patch("job_classifier.job_classifier.chat")
    def test_invalid_model_json_is_rejected(self, mock_chat):
        mock_chat.return_value = SimpleNamespace(
            message=SimpleNamespace(content="not json")
        )

        with self.assertRaises(ValidationError):
            classify_post("Hiring a Backend Engineer")

    @patch("job_classifier.job_classifier.chat")
    def test_invalid_model_output_fields_are_rejected(self, mock_chat):
        mock_chat.return_value = ollama_response(confidence=2.0)

        with self.assertRaises(ValidationError):
            classify_post("Hiring a Backend Engineer")


if __name__ == "__main__":
    unittest.main()
