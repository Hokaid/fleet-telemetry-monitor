# AI Interaction Log

## Interaction 1

**Prompt:** "help me implement this" with the pasted take-home project prompt for a fleet telemetry monitoring service.

**Output summary:** Codex inspected the empty repository, read the prompt, and implemented a FastAPI + SQLite backend, React + TypeScript dashboard, focused concurrency tests, load simulator, README, ADR, and this AI log.

**Corrections/redirections:** Codex chose SQLite with explicit transactions instead of adding a heavier database dependency, because the prompt allowed SQLite and the local repo was empty. The backend persistence layer was separated from FastAPI so concurrency tests can run without installing web dependencies.

## Reflection

- AI was useful for quickly turning an open-ended prompt into a runnable vertical slice with docs.
- The concurrency-sensitive requirements needed explicit manual design: atomic SQL increments, `BEGIN IMMEDIATE`, and unique partial indexes.
- I had to double-check that fault handling happens through the same transaction path whether triggered by telemetry or the status endpoint.
- I kept the dashboard simple and polling-based because the prompt values clarity and documentation over infrastructure breadth.
- The implementation should still be reviewed manually before submission, especially dependency versions and behavior under the reviewer environment.
