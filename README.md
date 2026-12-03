# RoleRadar

A local-first tool for classifying job-opportunity posts relevant to backend and
platform engineering.

## Local Docker installation (macOS and Linux)

RoleRadar runs its Django web application, Celery worker, and Redis in Docker.
Ollama runs natively on the host so it can use the host's available hardware
acceleration. Qwen3:8B is the default classification model.

### Prerequisites

- Docker Engine with the Docker Compose plugin, or Docker Desktop.
- Ollama installed and running on the host.
- Enough free disk space and memory for the Qwen3:8B model.

Install Ollama from [ollama.com](https://ollama.com), start it, and download the
model:

```bash
ollama pull qwen3:8b
```

### Configure

Clone the repository and create the local environment file:

```bash
git clone https://github.com/prithvitewatia/linkedin_job_filter.git
cd linkedin_job_filter
cp .env.example .env
```

Generate a secret key:

```bash
openssl rand -hex 32
```

Edit `.env` and replace `DJANGO_SECRET_KEY` with the generated value.

### Start RoleRadar

```bash
docker compose up --build -d
```

Open [http://localhost:8000](http://localhost:8000).

Check service status and logs:

```bash
docker compose ps
docker compose logs -f web worker
```

Stop the application:

```bash
docker compose down
```

Application data (SQLite database and uploaded files) is stored in the
`roleradar_data` Docker volume and remains available when containers are
recreated or the application image is rebuilt. To remove the application and
its data permanently, use `docker compose down -v`.

### Ollama connectivity

The Compose configuration points containers to
`http://host.docker.internal:11434`.

- **macOS:** Docker Desktop provides `host.docker.internal`.
- **Linux:** Compose adds the host-gateway name. Ollama must listen on an
  address reachable from Docker rather than only on the loopback interface.
  Configure the Ollama service's `OLLAMA_HOST` accordingly, restart Ollama,
  and use a host firewall to restrict access to the Docker bridge/network.
  Do not expose the Ollama port to the public internet.

If you use a different Ollama endpoint or model, change `OLLAMA_HOST` or
`OLLAMA_MODEL` in `.env`, then recreate the services:

```bash
docker compose up -d
```

### Back up and restore

Create a backup by stopping the services and archiving the named volume, or
copy the SQLite database and media directory from the volume while the
application is stopped. Keep backups outside Docker so they survive volume
removal.

## Dashboard

The home page at `/` shows relevant hiring posts sorted by classification
confidence. Use **Scan for more jobs** to upload a UTF-8 text file of posts.
The upload page includes a downloadable example, and the scan page displays
live batch progress before returning to the shortlist.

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

## Development setup (without Docker)

Use Python 3.12+ and uv. Install dependencies and refresh the lockfile after
changing project dependencies:

```bash
uv lock
uv sync
```

Start Redis and Ollama separately, ensure `qwen3:8b` is available, then run:

```bash
uv run python manage.py migrate
uv run python manage.py runserver
uv run celery -A linkedin_job_filter worker --loglevel=info
```

## Classifier tests

Run Django tests through Django's test runner so project settings and the app
registry are initialized:

```bash
uv run python manage.py test job_classifier.tests -v 2
uv run python manage.py test job_ingestor -v 2
uv run python manage.py test -v 2
```

The live integration tests call the local Ollama model and are skipped by
default. Make sure Ollama is running and the configured model is available:

```bash
RUN_OLLAMA_TESTS=1 uv run python manage.py test job_classifier.tests_live -v 2
```

Set `OLLAMA_MODEL` to test another model. The live tests are behavioral checks,
not deterministic unit tests, so review reasons and confidence when a case
fails.
