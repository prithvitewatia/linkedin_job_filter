# Instructions for AI agents

Setup and architecture are in `README.md`. The current state, decisions and roadmap are in `docs/project-status.md`: read it before starting work, and update it in the same change when you change what exists or what is planned. These rules apply to every change.

## Code quality

- Follow established best practices for Python, Django and Celery.
- Write code that is extensible, scalable and easy to maintain. Match the existing structure and patterns, for example per-provider adapters registered in `ATS_ADAPTERS` in `job_ingestor/ats.py`.
- Keep functions small and single-purpose. Reuse or extract shared logic instead of copying it.
- Do only what the task asks. No unrelated refactors or extra features.

## Fail fast and loud

Never write code that fails silently.

- No bare `except:`, no `except Exception: pass`, no swallowed exceptions.
- Do not return empty or default values to hide an error.
- Use `data["key"]` for required fields, not `.get()` with a silent default.
- Validate external data (ATS responses, uploaded files, LLM output) at the boundary and raise a specific error with context.
- Catch an exception only when you handle it meaningfully. If you catch it to record state or log it, re-raise it, as `poll_ats_source` does.

## Verification

- Do not rely on the existing tests. They are currently broken, so a pass or fail result is not evidence about your change.
- Always verify your own changes by running them, then report exactly what you ran and what happened. If you could not verify something, say so.
- Minimum checks: `python manage.py check` for any change. Add `python manage.py makemigrations --check --dry-run` when models change. Exercise the changed code path directly, for example from `python manage.py shell`.
- These commands need `DJANGO_SECRET_KEY` set (see `.env.example`). Code that touches Redis, such as the Celery tasks, also needs `REDIS_URL`.

## Git

- Make a single commit per change. If it needs fixing, amend it. Do not add multiple, WIP or fixup commits.
- Start the commit message with `[agent]`, for example `[agent] Add Greenhouse apply flow`.
