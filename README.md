# RoleRadar

RoleRadar is a local-first job search assistant. It collects job posts from company job boards, uses a language model running on your own machine to pick out the ones that match what you are looking for, and gives you one place to track every application. No job data or personal data leaves your computer.

![RoleRadar job tracker](assets/home.png)

## Capabilities

- **Automatic job collection.** Polls public job boards on Greenhouse, Lever (US and EU) and Ashby every six hours, or on demand from the admin. A starter list of companies is included, and you can add any company that uses these boards.
- **Location filter.** Keeps only jobs located in, or open remotely to, the countries you choose (India by default). It understands free-text locations such as "IN-Bengaluru", "Remote - India" or "Gurugram, Haryana".
- **Department filter.** Limits each company to the departments you care about, for example engineering.
- **Local classification.** A local [Ollama](https://ollama.com) model (`qwen3:8b` by default) decides whether each post is a real opening and whether it is relevant to you. Only relevant openings reach your shortlist, sorted by confidence.
- **Manual upload.** Paste job posts you find elsewhere, such as on LinkedIn, into a text file and upload it. RoleRadar classifies them in the background and shows progress.
- **Application tracker.** Each job is New, Applying, Applied or Ignored. Apply opens the application form and moves the job to Applying; mark it Applied once you submit. Add notes to any job.
- **Applicant data.** Keep your profile, resumes and saved answers to common application questions in one place, ready for the assisted apply feature that is in development.
- **No duplicates.** Repeated polls update existing jobs instead of creating copies. A job whose description changes is classified again.

![Uploading job posts](assets/scan_posts.png)

## Requirements

- Docker Engine with the Docker Compose plugin, or Docker Desktop (macOS or Linux).
- [Ollama](https://ollama.com) installed and running on the host, with enough free memory and disk space for the model.

RoleRadar's web app, background workers and Redis run in Docker. Ollama runs directly on the host so it can use the host's hardware acceleration.

## Set up

1. Download the model:

   ```bash
   ollama pull qwen3:8b
   ```

2. Clone the repository and create the environment file:

   ```bash
   git clone https://github.com/prithvitewatia/linkedin_job_filter.git
   cd linkedin_job_filter
   cp .env.example .env
   ```

3. Generate a secret key with `openssl rand -hex 32` and set it as `DJANGO_SECRET_KEY` in `.env`.

4. Create the database file and the folders for your personal data:

   ```bash
   touch db.sqlite3
   mkdir -p media resumes profile
   ```

   The database file must exist before the first start. Otherwise Docker creates a folder named `db.sqlite3` and the app cannot open its database.

5. On Linux only, make Ollama reachable from Docker: set Ollama's `OLLAMA_HOST` so it listens on an address the Docker network can reach (not only `127.0.0.1`), restart Ollama, and use a firewall so the port is reachable only from Docker, never from the internet. On macOS, Docker Desktop reaches Ollama on the host without changes.

6. Start RoleRadar:

   ```bash
   docker compose up --build -d
   ```

7. Create an admin account:

   ```bash
   docker compose exec web python manage.py createsuperuser
   ```

8. Load the starter list of companies and their engineering department filters:

   ```bash
   docker compose exec web python manage.py initalize_ingestion_sources
   docker compose exec web python manage.py add_post_filter_departments
   ```

## Run

| What | Where |
|---|---|
| Job tracker | [http://localhost:8000](http://localhost:8000) |
| Upload job posts | [http://localhost:8000/ingest/](http://localhost:8000/ingest/) |
| Admin (companies, applicant data) | [http://localhost:8000/admin/](http://localhost:8000/admin/) |
| Background task monitor (Flower) | [http://localhost:5555](http://localhost:5555) |

Start, stop and inspect the services:

```bash
docker compose up -d
docker compose down
docker compose ps
docker compose logs -f web worker beat
```

Your data stays in the project folder: the database in `db.sqlite3`, uploaded files in `media/`, and your applicant data in `resumes/` and `profile/`. It survives rebuilding and recreating the containers.

### Add a company

In the admin, add an **Ingestion source** with the company's name, its provider and its board slug, taken from the URL of its job board:

| Job board URL | Provider | Board slug |
|---|---|---|
| `https://boards.greenhouse.io/stripe` | Greenhouse | `stripe` |
| `https://jobs.lever.co/paytm` | Lever | `paytm` |
| `https://jobs.eu.lever.co/example` | Lever (EU) | `example` |
| `https://jobs.ashbyhq.com/linear` | Ashby | `linear` |

To poll it straight away, select it in the list and choose **Poll selected ATS sources now**. Otherwise it is polled with the others every six hours. The admin shows each source's last check, last success and last error. Clear **Active** to pause a source.

The countries jobs are kept for are set in `ATS_ALLOWED_COUNTRY_CODES` in `linkedin_job_filter/settings.py`.

### Upload job posts

Upload a UTF-8 `.txt` file at `/ingest/`, with one block per post:

```text
https://www.linkedin.com/posts/example-post
---POST---
Post text can span multiple lines.
---END-POST---
```

The batch page shows progress, duplicates and errors for each post.

### Add your applicant data

1. Put your resume PDF in `resumes/` and write your background document at `profile/background.md`. Fill in or remove every line that contains `TODO`.
2. In the admin, create your **Applicant profile**, add your PDF under **Resumes** and mark it as the default, and add any **Saved answers**.
3. Check the setup:

   ```bash
   docker compose exec web python manage.py check_apply_setup
   ```

Questions about work authorization, sponsorship, demographics, disability, veteran status, salary and notice period are never answered automatically: they use a saved answer or ask you. All of this data is personal, is excluded from git, and is stored unencrypted in the local database.

### Change the model

Set `OLLAMA_MODEL` (and `OLLAMA_HOST` if Ollama runs elsewhere) in `.env`, then run `docker compose up -d`.

## Run without Docker (development)

1. Install Python 3.12 or later and [uv](https://docs.astral.sh/uv/), and start Redis and Ollama locally.
2. In `.env`, remove `DATA_DIR`, `DATABASE_PATH` and `MEDIA_ROOT` so data is kept in the project folder, and set `REDIS_URL=redis://localhost:6379/0` and `OLLAMA_HOST=http://localhost:11434`.
3. Install and run, each long-running command in its own terminal:

   ```bash
   uv sync
   uv run python manage.py migrate
   uv run python manage.py runserver
   uv run celery -A linkedin_job_filter worker --loglevel=info
   uv run celery -A linkedin_job_filter beat --loglevel=info
   uv run celery -A linkedin_job_filter flower
   ```
