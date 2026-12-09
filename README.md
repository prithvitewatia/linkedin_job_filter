# RoleRadar

A local-first tool for finding backend and platform engineering opportunities without spending hours manually scanning job posts. RoleRadar uses a local Ollama model to classify posts and gives you a focused shortlist to review.

## See it in action

### Job shortlist

The dashboard brings classified opportunities into one place, sorted by classification confidence. Review the post, track its status, and keep notes as you work through applications.

![RoleRadar home dashboard](assets/home.png)

### Upload posts for classification

Upload a UTF-8 text file containing job posts. RoleRadar creates an ingestion batch and processes it in the background.

![RoleRadar post upload page](assets/scan_posts.png)

### Follow classification progress

The scan page shows batch progress and processing results while the Celery worker classifies posts.

![RoleRadar classification progress](assets/classifying_job_submitted.png)

## How the apps fit together

Jobs flow one way through three Django apps, and each depends only on the ones before it:

1. `job_ingestor` fetches jobs (ATS APIs and uploaded posts) and stores them.
2. `job_classifier` scores each job against your preferences.
3. `job_agent` owns everything about applying: the job tracker (New, Applying, Applied, Ignored, notes), application attempts, and your applicant data.

## Features

- **Local-first classification:** job posts are classified with Ollama running on your machine; Qwen3:8B is the default model.
- **Focused shortlist:** relevant hiring posts are surfaced on the dashboard.
- **Application tracking:** Apply opens the job's application form (or the post, for LinkedIn uploads) and moves it to Applying; mark it Applied once you submit, or Ignore jobs you do not want. Add notes to any job.
- **Background ingestion:** Celery processes uploaded batches asynchronously.
- **Duplicate protection:** Redis locks reduce duplicate work, with a database uniqueness constraint as the final guard.

## Local Docker installation (macOS and Linux)

RoleRadar runs its Django web application, Celery worker, and Redis in Docker. Ollama runs natively on the host so it can use the host's available hardware acceleration.

### Prerequisites

- Docker Engine with the Docker Compose plugin, or Docker Desktop.
- Ollama installed and running on the host.
- Enough free disk space and memory for the Qwen3:8B model.

Install Ollama from [ollama.com](https://ollama.com), start it, and download the model:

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
Monitor Celery workers and tasks in Flower at [http://localhost:5555](http://localhost:5555).

Check service status and logs:

```bash
docker compose ps
docker compose logs -f web worker
```

Stop the application:

```bash
docker compose down
```

Application data (SQLite database and uploaded files) is stored in the `roleradar_data` Docker volume and remains available when containers are recreated or the application image is rebuilt. To remove the application and its data permanently, use `docker compose down -v`.

### Ollama connectivity

The Compose configuration points containers to `http://host.docker.internal:11434`.

- **macOS:** Docker Desktop provides `host.docker.internal`.
- **Linux:** Compose adds the host-gateway name. Ollama must listen on an address reachable from Docker rather than only on the loopback interface. Configure the Ollama service's `OLLAMA_HOST` accordingly, restart Ollama, and use a host firewall to restrict access to the Docker bridge/network. Do not expose the Ollama port to the public internet.

If you use a different Ollama endpoint or model, change `OLLAMA_HOST` or `OLLAMA_MODEL` in `.env`, then recreate the services:

```bash
docker compose up -d
```

### Back up and restore

Create a backup by stopping the services and archiving the named volume, or copy the SQLite database and media directory from the volume while the application is stopped. Keep backups outside Docker so they survive volume removal.

## Automatic ATS ingestion (MVP)

RoleRadar can poll public job boards from Greenhouse, Lever (US and EU), and
Ashby. These are read-only public job-posting endpoints; RoleRadar does not
log in to career sites or submit applications.

### Configure a company source

Create an admin account:

```bash
docker compose exec web python manage.py createsuperuser
```

Open [http://localhost:8000/admin/](http://localhost:8000/admin/) and add an
**Ingestion source** with:

- **Name:** company display name (for example, Acme).
- **Provider:** Greenhouse, Lever, Lever (EU), or Ashby.
- **Board slug:** the company identifier from its ATS career-page URL.

Examples:

| Career-page URL | Provider | Board slug |
|---|---|---|
| `https://boards.greenhouse.io/stripe` | Greenhouse | `stripe` |
| `https://jobs.lever.co/palantir` | Lever | `palantir` |
| `https://jobs.eu.lever.co/example` | Lever (EU) | `example` |
| `https://jobs.ashbyhq.com/linear` | Ashby | `linear` |

Save the source, select it in the Ingestion sources list, and choose
**Poll selected ATS sources now** from the admin action menu to run an
immediate poll. Active sources are also polled automatically every six hours
by the Celery Beat service.

New jobs are persisted first and classified asynchronously by the existing
Ollama classifier. Repeated polls update the last-seen timestamp instead of
creating duplicate records. URLs have common tracking parameters removed
before matching; source-provided job IDs are also used for matching within
the same board. A changed description invalidates the previous classification
and queues a fresh one.

### Location filter

Every provider is filtered after fetching so that only jobs located in, or
remote from, the countries in `ATS_ALLOWED_COUNTRY_CODES` (ISO 3166-1 alpha-2,
default `("IN",)` in `linkedin_job_filter/settings.py`) are stored. A structured
country from the API is used when available (Lever `country`, Ashby
`addressCountry`); otherwise the location text is resolved with `pycountry` and
`geonamescache`. A job open in several locations is kept if any of them is in an
allowed country. "Remote - India" is kept, and so is a remote job that names no
country ("Remote", "Anywhere", "Worldwide"), since it is open to candidates in
India. Regions that exclude India ("EMEA", "Europe", "North America") are
skipped silently, like any job whose locations are all known and outside India.
A job is skipped with a warning only when a location could not be determined and
none is in India, for example a region that may include India ("APAC", "APJ") or
an unknown place. The warning lists just those locations and is logged once per
distinct location per poll
(`docker compose logs worker | grep "could not determine location"`).
Common formats are understood: "India Locations", "IN-Bengaluru", "Remote - OR"
(a US state), a bare "GB" (a country code), street addresses and "San Francisco
Bay Area". The filter
applies to jobs fetched from now on; jobs already stored are not removed.

### Applicant data

The apply feature fills forms from data you provide. All of it is personal and gitignored.

1. Create the folders next to `manage.py`: `mkdir -p resumes profile`.
2. Put your resume PDF in `resumes/`, and the background document the answers are
   grounded in at `profile/background.md`. Lines containing `TODO` must be filled in
   or removed.
3. In the admin (`/admin/`), create your **Applicant profile** (one row), register the
   PDF under **Resumes** and mark it as the default, and add any **Saved answers**.
   A saved answer is found again by its normalized question, so "Expected CTC?" and
   "expected ctc" are the same entry.
4. Check the setup with `docker compose exec web python manage.py check_apply_setup`.

Questions about work authorization, sponsorship, demographics (EEO), disability,
veteran status, salary and notice period are never generated: they use a saved
answer or ask you. The rules are in `job_agent/questions.py`. Data is stored
unencrypted in the local SQLite database.

Check polling and classification activity with:

```bash
docker compose logs -f beat worker
```

The source's last check, last successful poll, and most recent error are
visible in Django admin. A source can be paused by clearing **Active**.

## Manual text-file ingestion

Upload a UTF-8 `.txt` file at `/ingest/`. Each post block is formatted as:

```text
https://www.linkedin.com/posts/example-post
---POST---
Post text can span multiple lines.
---END-POST---
```

Each upload creates a batch processed by a Celery worker. The batch page reports progress, duplicates, and per-post errors.

## Development setup (without Docker)

Use Python 3.12+ and uv. Install dependencies and refresh the lockfile after changing project dependencies:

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

In another terminal, start Flower to monitor Celery:

```bash
uv run celery -A linkedin_job_filter flower
```

## Tests

Run Django tests through Django's test runner so project settings and the app registry are initialized:

```bash
uv run python manage.py test job_classifier.tests -v 2
uv run python manage.py test job_ingestor -v 2
uv run python manage.py test job_agent -v 2
uv run python manage.py test -v 2
```

The live integration tests call the local Ollama model and are skipped by default. Make sure Ollama is running and the configured model is available:

```bash
RUN_OLLAMA_TESTS=1 uv run python manage.py test job_classifier.tests_live -v 2
```

Set `OLLAMA_MODEL` to test another model. The live tests are behavioral checks, not deterministic unit tests, so review reasons and confidence when a case fails.
