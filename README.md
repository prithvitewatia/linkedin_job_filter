# Personal-job-post-filter

A personal tool for classifying job-opportunity posts relevant to backend and
platform engineering.

## Dashboard

The home page at `/` shows relevant hiring posts sorted by classification
confidence. Use **Scan for more jobs** to upload a text file of LinkedIn posts.
The upload page includes a downloadable example, and the scan page displays live
batch progress before returning to the shortlist.

## Classifier tests

Run Django tests through Django's test runner so project settings and the app
registry are initialized:

```bash
uv run python manage.py test job_classifier.tests -v 2
```

The live integration tests call the local Ollama model and are skipped by
default. Make sure Ollama is running and the configured model is available
(default: `qwen3:8b`):

```bash
RUN_OLLAMA_TESTS=1 uv run python manage.py test job_classifier.tests_live -v 2
```

Set `OLLAMA_MODEL` to test another local model, for example:

```bash
OLLAMA_MODEL=qwen3:8b RUN_OLLAMA_TESTS=1 uv run python manage.py test job_classifier.tests_live -v 2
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

## Running tests

Use Django's test runner for Django app tests; do not run them with
`python -m unittest`, because that does not initialize Django settings or the
app registry.

Run the ingestion and dashboard tests:

```bash
uv run python manage.py test job_ingestor -v 2
```

Run the complete test suite:

```bash
uv run python manage.py test -v 2
```

Refresh dependencies with `uv lock && uv sync` after pulling the ingestion changes.
