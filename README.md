# Personal-job-post-filter

A personal tool for classifying job-opportunity posts relevant to backend and
platform engineering.

## Classifier tests

The mocked unit tests do not require Ollama to be running:

```bash
python -m unittest job_classifier.tests -v
```

The live integration tests call the local Ollama model and are skipped by
default. Make sure Ollama is running and the configured model is available
(default: `qwen3:8b`):

```bash
RUN_OLLAMA_TESTS=1 python -m unittest job_classifier.tests_live -v
```

Set `OLLAMA_MODEL` to test another local model, for example:

```bash
OLLAMA_MODEL=qwen3:8b RUN_OLLAMA_TESTS=1 python -m unittest job_classifier.tests_live -v
```

The live tests are behavioral checks, not deterministic unit tests. Model
responses can vary, so run them when changing the prompt or model and review
the reason/confidence when a case fails.
