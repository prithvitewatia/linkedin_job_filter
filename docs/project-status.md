# Project status and roadmap

Read this before starting work, and update it in the same change when you change what exists or what is planned. Last verified against branch `agent/assisted-apply` (based on `a4987fd`) on 2026-12-11. If the code and this file disagree, the code is right: fix this file.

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
- Actions (POST, under `/agent/jobs/<id>/`): Apply (status Applying, queues an assisted `Application` for the observer; see Assisted apply below), Mark applied, Abandon (back to New), Ignore, Restore, notes. Transitions run in `transaction.atomic` on a row locked with `select_for_update`; an invalid transition returns HTTP 409.
- Models: `Tracking` (one row per job, current state), `Application` (one attempt: mode `manual` or `assisted`, status `opened/submitted/aborted`, `claimed_at` for assisted ones; a unique constraint allows one open application per job), `ApplicantProfile` (single row), `Resume` (PDF file name inside `resumes/`, one default), `SavedAnswer` (keyed by normalized question). All are in the Django admin.
- `questions.py`: `normalize_question` and `classify_question` (restricted, fixed, free text), plain code, restricted checked first. `background.py` loads `profile/background.md` and refuses `TODO` lines. `check_apply_setup` checks profile, default resume and background document.
- Apply tracking moved here from `job_ingestor` (migrations `job_ingestor/0006` to `0010`, `job_agent/0002` and `0003`). The owner has applied them on his database.

### Proven in a spike (no repo code)
Claude Code on the owner's Mac, with the Playwright MCP browser and a written prompt, filled real application forms on all three portals: MongoDB (Greenhouse, form embedded in a company page), Paytm (Lever) and ClickHouse (Ashby). The owner reviewed each form and pressed Submit himself. Each took 1 to 2.5 minutes of model time; estimated cost $0.35 to $1.31 per application (Sonnet 5.5 and Opus 5.5; the larger figure was Opus). Findings that shape the design:
- Restricted questions (sponsorship, gender, race, veteran status) were asked, not guessed.
- Typing "Male" in a dropdown selected "Female". Select by exact option text and read the value back.
- A reCAPTCHA-protected Greenhouse form submitted without a challenge; Paytm needed the user to solve something. The user handles captchas.
- Code rule gaps found with real questions: the bare label "Race" classifies as free text; consents (for example "I consent to AI evaluating my candidacy") have no category; yes/no experience questions ("Have you built developer tools?") are claims about the user, not profile fields.
- The agent followed written instructions in `profile/background.md` (for example the Gurugram or Noida location rule) over the database profile.

## Assisted apply (in progress)

Direction decided by the owner: an agent in Claude Code on his Mac drives a Playwright browser, fills the form from his data and stops for his review. He solves captchas and presses Submit. No API key; no unattended runs.

Flow, decided by the owner on 2026-12-11:
1. Apply on the tracker replaces the old manual flow. It moves the job to Applying and creates an `Application` with mode `assisted`. No browser opens from the web UI.
2. The observer, `scripts/apply_observer.py`, runs on the host. It long-polls: `POST /agent/assisted/claim/?wait=25` returns a claimed but unfinished application first, otherwise the oldest queued one, and sets `claimed_at`. If none is waiting, the request subscribes to the Redis channel `job_agent:assisted_queued` (`job_agent/wakeup.py`) and waits for up to `wait` seconds (maximum 30). `Tracking.start_application` publishes to that channel after commit, so an Apply click wakes the request in about 0.1 s. The channel is only a hint and the database stays the source of truth: the request also re-checks the database every 5 seconds, so a lost hint delays a job but never loses it. With Redis down, a claim that waits and Apply both return 503 with the cause (Apply's job stays queued). `web` runs gunicorn with `--threads=4` so a waiting claim does not block the UI.
3. The observer starts a fresh interactive `claude` session per job, in the project root, with a prompt rendered from `job_agent/templates/job_agent/apply_prompt.txt` (based on the spike prompt). The prompt's paths are relative to the project root because the web app runs in Docker.
4. The owner reviews the form, submits it, closes the browser and replies "submitted" (or "abort"). The session runs the curl command in its prompt, `POST /agent/assisted/applications/<id>/submitted/` (`mark_applied`) or `.../abort/` (`abandon_application`).
5. The observer checks `GET /agent/assisted/applications/<id>/` every second. Once the application is closed, it ends the session and waits for the next job. If the session ends before the job is reported, the observer stops; the job stays in Applying and is picked up first on the next run.

The endpoints are CSRF-exempt and require `Authorization: Bearer <ASSISTED_APPLY_TOKEN>`, which is shared through `.env`. They return 503 while the token is unset.

Session cost and privacy: the prompt (`job_agent/templates/job_agent/apply_prompt.txt`) puts what is the same for every job first (rules, the contents of `profile/background.md`, the contents of `profile/question_answer_history.md`) and the job last (URL, company, title, report addresses), so the model's prompt cache can reuse the start. The observer starts each session with `--session-id`, `--exclude-dynamic-system-prompt-sections` and optionally `--model`, `--effort` and `CLAUDE_EXTRA_ARGS`, and deletes the session's saved transcript (`~/.claude/projects/<project dir>/<id>.jsonl`) when the job closes unless `KEEP_SESSION_TRANSCRIPTS=1`. The claim returns 409 if `background.md` is missing, empty or has TODO placeholders, before claiming. Not measured: how much caching actually saves in a real session, and which model and effort suit form filling.

Done (phase 1): the Apply click lands on the Applying tab, and the job card shows "Queued" or "The agent is filling the form"; `assisted` mode, `claimed_at` (migration `job_agent/0004`), the endpoints in `job_agent/views.py` and `job_agent/assisted.py`, the prompt template, the observer and the README section. Not yet run with real Claude Code and a live form; it was verified with a stand-in for `claude`.

Next (phase 2, proposals):
- Wrap the endpoints in an MCP server so the session calls tools instead of curl.
- Try server-sent events: an SSE endpoint can listen on the same Redis channel through `wakeup.subscribe()`, replacing the held claim request. The owner wants to compare it with the current approach.
- Fix the `classify_question` gaps found in the spike (bare "Race", consents, yes/no experience questions).

## Other documents 

- `docs/indian-job-sources-plan.md`: proposed plan for adding job sources for Indian companies (not started).
