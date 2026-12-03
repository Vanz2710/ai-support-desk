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

## 2026-12-02: Gemini embeddings silently merged a batch into one vector

- **What:** `GeminiEmbedder` passed a list of strings to `embed_content`. `gemini-embedding-2` is
  multimodal and treats such a list as the parts of *one* input, so it returned a single embedding for
  64 texts. The offline tests didn't catch it, because the stub returned one vector per string, which
  matched the assumption rather than the real API.
- **Why wrong:** Without the `zip(..., strict=True)` in the ingest, 64 chunks would have been stored with
  the wrong vectors, or the extra chunks silently dropped. Retrieval would have been quietly broken.
- **Fix:** Wrap each text in its own `types.Content`. The embedder now raises if the number of embeddings
  differs from the number of inputs, with a test for that. Rule: probe a new provider's batch semantics
  against the live API with 2–3 inputs before bulk use, and never trust a stub written from assumptions.

## 2026-12-02: default model chosen from the docs, not from a live call

- **What:** The default Gemini model was set to `gemini-3.8-flash` because the docs list it as stable.
  On the free tier it returned 503 "high demand" on every call, and `gemini-3.6-flash` timed out.
- **Why wrong:** "Stable and listed" doesn't mean "usable on the free tier right now".
- **Fix:** Probed the candidates live and switched the default to `gemini-3.5-flash-lite`, which answered
  every call in 1–5 s and triaged the test questions correctly. Rule: choose defaults from a live probe.

## 2026-12-03: prompt example copied from the eval set

- **What:** To fix multi-part retrieval, I added a `search_queries` example to the triage prompt that was
  basically the failing eval question split in two ("protect endpoint require logged-in user", "test
  endpoint with TestClient"). The model returned that example word for word.
- **Why wrong:** A prompt tuned to the eval question makes the eval measure the prompt's memory, not the
  system. The copied query also dropped the context that mattered ("test a *protected* endpoint").
- **Fix:** Replaced it with an unrelated example (streaming + caching) that shows how to keep context in
  each sub-query. Rule: prompt examples must never come from `eval/questions.jsonl`.

