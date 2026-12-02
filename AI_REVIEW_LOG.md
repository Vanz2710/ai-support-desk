# AI review log

Mistakes made or nearly made by the coding agent, caught in review. Format: what happened, why it was
wrong, and the rule or test added.

## 2026-12-02: ingesting release notes

- **What:** The first ingest dry run indexed `release-notes.md`, which produced 1,061 of 2,313 chunks.
- **Why wrong:** Changelog lines ("Bump X from 1.2 to 1.3") would dominate retrieval for version and upgrade
  questions and dilute real documentation.
- **Fix:** Added an `exclude` list to `collections.yaml` and a test (`test_load_collection_with_exclude`).
  Always check the dry-run stats (chunk count per doc) before embedding.

## 2026-12-02: every embedding error mapped to 503

- **What:** The Voyage embedder first caught the base `VoyageError` and raised `ProviderUnavailable`.
- **Why wrong:** An invalid API key or a malformed request would show up as "busy, try again" (503) instead of
  a real error, which hides configuration bugs.
- **Fix:** Only rate-limit, connection, server and service-unavailable errors map to 503.

## 2026-12-02: eval runs would have written to production tables

- **What:** The first eval design called the pipeline with the production store.
- **Why wrong:** Every eval run would create tickets and request logs, which would inflate the dashboard
  and the auto-resolution rate.
- **Fix:** `run_eval.py` uses an `EvalStore` that searches Postgres but keeps writes in memory.

## 2026-12-02: unauthenticated ticket endpoints

- **What:** `/tickets` and `/stats` were first written without auth.
- **Why wrong:** Tickets contain user questions and optional emails (CLAUDE.md rule 5: minimal data).
  Anyone with the URL could read them.
- **Fix:** `X-Admin-Token` is required (constant-time compare), with tests in `test_api.py`.
