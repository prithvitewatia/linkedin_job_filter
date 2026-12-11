# Project status and roadmap

Read this before starting work, and update it in the same change when you change what exists or what is planned. Last verified against `main` at `6f5fd88` on 2026-12-11. If the code and this file disagree, the code is right: fix this file.

## Rules from the owner

- Do not assume. If something is unclear, ask.
- The test suite is broken. Verify by running the changed code and report exactly what ran.

## Architecture

Jobs flow one way through three Django apps. Each depends only on the ones before it.

1. `job_ingestor`: fetches jobs and stores `JobPost`. Knows nothing about applying.
2. `job_classifier`: scores each job (`Classification`) with a local Ollama model (`qwen3:8b`).
3. `job_agent`: everything about applying.

## Done

### job_ingestor
- ATS sources: `IngestionSource` for Greenhouse, Lever, Lever (EU) and Ashby. 56 are seeded from `job_ingestor/static/job_ingestor/initial_ingestion_sources.csv` (37 Greenhouse, 16 Ashby, 3 Lever) by the `initalize_ingestion_sources` command. Polled by Celery Beat every 6 hours and from an admin action.
- One adapter per provider, registered in `ATS_ADAPTERS` (`ats.py`). Per-source filters live in `extra_filter_fields` (for example engineering departments, filled by `add_post_filter_departments`).
- Location filter (`locations.py`, `README.md` section "Location filter"): keeps jobs located in, or remote from, `ATS_ALLOWED_COUNTRY_CODES` (`("IN",)`). Logs a warning once per distinct location per poll when a location cannot be determined.
- `JobPost.apply_url` is the form URL (Greenhouse `absolute_url`; Lever and Ashby `applyUrl`). `JobPost.open_url` is `apply_url` or, if blank, `url`.
- Duplicate handling: `_canonical_job_url` (`tasks.py`) strips only `utm_*`, `fbclid`, `gclid`, `ref`, `source` and `trk` from URLs, so `gh_jid` on custom career pages survives, source job IDs match within a board, and a changed description invalidates the classification.
- Manual upload of LinkedIn post text at `/ingest/` (batches processed by Celery). LinkedIn has no public feed API, so this is rarely used.

### job_classifier
- `Classification` (`is_hiring`, `is_relevant`, `confidence`, reason) from the local model. A job shows on the dashboard only when both flags are true.

### job_agent (tracker and applicant data)
- Tracker page at `/` (view `job_agent.views.home`): tabs New, Applying, Applied, Ignored, with notes per job. A job with no `Tracking` row is New.
- Actions (POST, under `/agent/jobs/<id>/`): Apply (opens `open_url`, status Applying, creates a manual `Application`), Mark applied, Abandon (back to New), Ignore, Restore, notes. Transitions run in `transaction.atomic` on a row locked with `select_for_update`; an invalid transition returns HTTP 409.
- Models: `Tracking` (one row per job, current state), `Application` (one attempt: mode `manual`, status `opened/submitted/aborted`; a unique constraint allows one open application per job), `ApplicantProfile` (single row), `Resume` (PDF file name inside `resumes/`, one default), `SavedAnswer` (keyed by normalized question). All are in the Django admin.
- `questions.py`: `normalize_question` and `classify_question` (restricted, fixed, free text), plain code, restricted checked first. `background.py` loads `profile/background.md` and refuses `TODO` lines. `check_apply_setup` checks profile, default resume and background document.
- Apply tracking moved here from `job_ingestor` (migrations `job_ingestor/0006` to `0010`, `job_agent/0002` and `0003`). The owner has applied them on his database.

### Proven in a spike (no repo code)
Claude Code on the owner's Mac, with the Playwright MCP browser and a written prompt, filled real application forms on all three portals: MongoDB (Greenhouse, form embedded in a company page), Paytm (Lever) and ClickHouse (Ashby). The owner reviewed each form and pressed Submit himself. Each took 1 to 2.5 minutes of model time; estimated cost $0.35 to $1.31 per application (Sonnet 5.5 and Opus 5.5; the larger figure was Opus). Findings that shape the design:
- Restricted questions (sponsorship, gender, race, veteran status) were asked, not guessed.
- Typing "Male" in a dropdown selected "Female". Select by exact option text and read the value back.
- A reCAPTCHA-protected Greenhouse form submitted without a challenge; Paytm needed the user to solve something. The user handles captchas.
- Code rule gaps found with real questions: the bare label "Race" classifies as free text; consents (for example "I consent to AI evaluating my candidacy") have no category; yes/no experience questions ("Have you built developer tools?") are claims about the user, not profile fields.
- The agent followed written instructions in `profile/background.md` (for example the Gurugram or Noida location rule) over the database profile.

## [Feature to start]: Integrate assisted apply into the app (in the job_agent)

Direction decided by the owner: an agent in Claude Code on his Mac drives a Playwright browser, fills the form from his data and stops for his review. He solves captchas and presses Submit. No API key; no unattended runs. Items below are proposals unless stated.

- When the user clicks the apply button, the job apply url is passed to a prompt template and a process for applying to the job is started.
- Needs to discuss with claude, what is the best way to achieve this, because during applying, job needs to moved into applying state,
  claude needs to process the form and after job is submitted by the user, it needs to be mark applied 
  (so a communication channel between the job_agent and claude code)


## Other documents 

- `docs/indian-job-sources-plan.md`: proposed plan for adding job sources for Indian companies (not started).
