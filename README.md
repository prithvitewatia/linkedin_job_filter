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

## Manual text-file ingestion

Upload a UTF-8 `.txt` file at `/ingest/`. Each post block is formatted as:

```text
https://www.linkedin.com/posts/example-post
---POST---
Post text can span multiple lines.
---END-POST---
```

Each upload creates a batch processed by a Celery worker. The batch page reports
progress, duplicates, and per-post errors. Redis locks reduce duplicate work;
the database's unique URL constraint is the authoritative duplicate guard.

Start Redis, Django, and a worker:

```bash
uv run python manage.py migrate
uv run python manage.py runserver
uv run celery -A linkedin_job_filter worker --loglevel=info
```

Refresh dependencies with `uv lock && uv sync` after pulling the ingestion changes.
