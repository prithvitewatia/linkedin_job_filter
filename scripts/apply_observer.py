#!/usr/bin/env python3
"""Assisted apply observer. Run it on the host, not in Docker.

It asks the app for the next queued job (Apply on the tracker queues one) and
the app answers the moment one is queued: the request waits on the server, so
there is no polling delay. For each job it starts a fresh interactive Claude Code session in
this terminal, which fills the form in the Playwright browser and stops for
your review. You submit the form yourself and reply "submitted" (or "abort");
the session reports it to the app and the observer then closes the session
and waits for the next job.

If a session ends before the job is reported, the observer stops. The job
stays in Applying and is picked up first the next time the observer runs.

Usage, from anywhere:
    python3 scripts/apply_observer.py

Settings, from the environment or the project's .env file:
    ASSISTED_APPLY_TOKEN   required, the same value the app uses
    APPLY_OBSERVER_URL     the app's address, default http://localhost:8000
    CLAUDE_BIN             the Claude Code command, default "claude"
    CLAUDE_MODEL           optional, passed as --model (for example "sonnet")
    CLAUDE_EFFORT          optional, passed as --effort (for example "medium")
    CLAUDE_EXTRA_ARGS      optional, more flags for claude, split like a shell line
    KEEP_SESSION_TRANSCRIPTS  set to 1 to keep Claude Code's saved transcript of
                           each session; by default it is deleted once the job closes

Standard library only, so it runs with the system Python.
"""
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# The claim request waits this long on the server for a job before returning
# empty, and the observer immediately asks again.
CLAIM_WAIT_SECONDS = 25
# While a session runs, how often to check whether the job was reported.
SESSION_CHECK_SECONDS = 1
# Pause after an empty claim, so a server that ignores the wait cannot be hammered.
IDLE_PAUSE_SECONDS = 1


class ObserverError(Exception):
    """The observer cannot continue."""


def read_setting(name, default=None):
    """Read a setting from the environment, then from the project's .env."""
    if os.environ.get(name):
        return os.environ[name]
    env_file = PROJECT_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == name and value.strip():
                return value.strip()
    if default is None:
        raise ObserverError(f"{name} is not set in the environment or in {env_file}.")
    return default


class AppClient:
    def __init__(self, base_url, token):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _request(self, method, path, timeout=30):
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            method=method,
            headers={"Authorization": f"Bearer {self.token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
                return response.status, json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace").strip()
            raise ObserverError(f"{method} {path} failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ObserverError(f"Cannot reach the app at {self.base_url}: {exc.reason}") from exc

    def claim_next(self):
        """Return the next job to fill, or None when none is waiting."""
        status, data = self._request(
            "POST", f"/agent/assisted/claim/?wait={CLAIM_WAIT_SECONDS}",
            timeout=CLAIM_WAIT_SECONDS + 15,
        )
        return data if status == 200 else None

    def application_status(self, application_id):
        _, data = self._request("GET", f"/agent/assisted/applications/{application_id}/")
        return data["status"]


def claude_command(claude_bin, session_id, prompt):
    """The command that starts one session. Settings come from the environment or .env."""
    command = [
        claude_bin,
        "--session-id", session_id,
        # Keep per-machine details (working directory, git status) out of the
        # system prompt so its start is the same for every session.
        "--exclude-dynamic-system-prompt-sections",
    ]
    for flag, name in (("--model", "CLAUDE_MODEL"), ("--effort", "CLAUDE_EFFORT")):
        value = read_setting(name, "")
        if value:
            command += [flag, value]
    command += shlex.split(read_setting("CLAUDE_EXTRA_ARGS", ""))
    return command + [prompt]


def transcript_path(session_id):
    """Where Claude Code saves a session: ~/.claude/projects/<cwd with symbols as dashes>/<id>.jsonl."""
    project_dir = re.sub(r"[^A-Za-z0-9]", "-", str(PROJECT_ROOT))
    return Path.home() / ".claude" / "projects" / project_dir / f"{session_id}.jsonl"


def delete_transcript(session_id):
    """Remove the saved transcript, which holds the answers given in the session."""
    path = transcript_path(session_id)
    if path.is_file():
        path.unlink()
        print(f"Deleted the session transcript {path.name}.", flush=True)
    else:
        print(f"No transcript found at {path}; nothing deleted.", file=sys.stderr, flush=True)


def run_session(client, job, claude_bin):
    """Run one Claude Code session for a job until the job is reported closed.

    Returns True when the job was reported, False when the session ended first.
    """
    application_id = job["application_id"]
    session_id = str(uuid.uuid4())
    env = {**os.environ, "ASSISTED_APPLY_TOKEN": client.token}
    # The session shares this terminal. Ctrl-C belongs to Claude Code while it runs.
    previous_handler = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        session = subprocess.Popen(
            claude_command(claude_bin, session_id, job["prompt"]), cwd=PROJECT_ROOT, env=env,
        )
        while session.poll() is None:
            time.sleep(SESSION_CHECK_SECONDS)
            if client.application_status(application_id) != "opened":
                session.terminate()
                session.wait(timeout=30)
                return True
        return client.application_status(application_id) != "opened"
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        if read_setting("KEEP_SESSION_TRANSCRIPTS", "") != "1":
            delete_transcript(session_id)


def observe():
    client = AppClient(
        read_setting("APPLY_OBSERVER_URL", "http://localhost:8000"),
        read_setting("ASSISTED_APPLY_TOKEN"),
    )
    claude_bin = read_setting("CLAUDE_BIN", "claude")
    print(f"Watching {client.base_url} for jobs to apply to. Ctrl-C to stop.", flush=True)
    while True:
        job = client.claim_next()
        if job is None:
            time.sleep(IDLE_PAUSE_SECONDS)
            continue
        print(
            f"\nApplying to job {job['job_id']}: {job['title'] or 'untitled'} at "
            f"{job['company'] or 'unknown company'}\n{job['apply_url']}\n",
            flush=True,
        )
        if not run_session(client, job, claude_bin):
            raise ObserverError(
                f"The session for application {job['application_id']} ended before it was "
                "reported. The job stays in Applying; run the observer again to finish it, "
                "or use Mark as applied or Didn't apply on the tracker."
            )
        print(f"Application {job['application_id']} closed. Waiting for the next job.", flush=True)


def main():
    try:
        observe()
    except KeyboardInterrupt:
        print("\nObserver stopped.")
    except ObserverError as exc:
        print(f"Observer stopped: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
