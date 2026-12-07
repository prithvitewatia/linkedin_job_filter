# AI-assisted development workflow

This document defines how coding agents must work in this repository. It complements the root `AGENTS.md`.

## 1. Start with repository state

Before editing:
- Run `git status --short --branch`.
- Confirm the current branch and inspect recent commits.
- Do not discard, overwrite, stage, or include user changes.
- Read root `AGENTS.md`, `README.md`, and the relevant implementation. The existing test suite is currently known to be unreliable; do not treat it as the source of truth.
- Identify all affected call sites before changing shared APIs, models, task contracts, or configuration.

If the working tree is dirty, preserve those changes. Do not use destructive commands such as `git reset --hard`, `git clean -fd`, or broad checkout/restore commands.

## 2. Plan and implementation

For non-trivial changes, write a short plan before implementation. Keep the patch scoped to the requested behavior.

- Follow existing patterns rather than introducing parallel designs.
- Prefer explicit, typed, validated contracts.
- Required configuration and required data must fail clearly when absent or invalid.
- Catch only errors that have a defined recovery path. Record or surface failures; never silently continue.
- Avoid unrelated refactors and formatting churn.
- Update documentation when user-visible behavior, setup, or configuration changes.

## 3. Tests

- Add regression tests for bugs and behavior changes.
- Use mocks for Ollama and other external services in ordinary unit tests.
- Keep live Ollama tests explicitly opt-in.
- Run focused tests, then the full suite when feasible.
- For model changes, create migrations and run the migration consistency check.
- State clearly which commands ran and whether they passed. Do not infer test success from code inspection.

## 4. Commit message convention

Every commit created by a coding agent MUST start with the exact prefix:

```text
[agent]
```

Examples:

```text
[agent] add ATS source configuration
[agent] fix provider response parsing
[agent] add regression tests for duplicate ingestion
```

This rule applies to every agent-created commit, including intermediate commits, fixups, and commits created during review feedback. Do not create an agent commit without the prefix.

Human-authored commits do not need this prefix.

## 5. Squash all commits from one agent work session

All commits created by the same coding-agent work session must be squashed into **one** commit before the work is presented as complete or merged.

Example starting history:

```text
[agent] added new class
added functionality for class
[agent] improv func1
[agent] improv func2
```

Required final history:

```text
[agent] add new class and implement functionality; improve func1 and func2
```

The rule is:
- The final agent commit contains the complete work from that agent session.
- Its subject starts with `[agent]`.
- Keep human-authored commits separate; never squash a human commit into an agent commit.
- Do not squash commits from separate agents or unrelated work sessions together.
- Do not rewrite shared/public history unless the user explicitly authorizes it and the target branch/workflow makes rewriting safe.
- Prefer working on a dedicated feature branch and producing one final agent commit. If intermediate commits are necessary, squash them on that branch before opening/updating a PR.
- If the agent cannot safely squash (for example, the branch contains other people's commits or has been shared), stop and explain the constraint rather than force-pushing.

## 6. Pull requests

- Keep the PR focused on one coherent change.
- Explain the motivation, implementation, test evidence, migrations/configuration, and any limitations.
- Ensure the branch contains a single squashed agent commit (plus its existing base history) before requesting review.
- Do not merge a PR unless explicitly asked.
- Never claim that commits were squashed unless the resulting branch history has been inspected and verified.

## 7. Final response

Report:
- What changed.
- Tests/checks run and exact outcomes.
- Commit SHA and subject, if a commit was created.
- Whether the agent work is represented by exactly one commit.
- Any follow-up steps or known limitations.
