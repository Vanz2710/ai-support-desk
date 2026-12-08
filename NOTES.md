# Notes and decisions

## 2026-12-02: switched the default provider to Gemini's free tier

The project has a $0 budget, and the Anthropic and Voyage APIs are pay-as-you-go. Gemini's free tier covers
both the LLM (`gemini-3.5-flash-lite`) and embeddings (`gemini-embedding-2`) with one key and no card. The Claude
and Voyage providers are kept, so switching back is `LLM_PROVIDER=anthropic` / `EMBEDDING_PROVIDER=voyage`.

- Structured output uses `generate_content` with `response_mime_type="application/json"` and
  `response_json_schema=<Pydantic schema>`, validated with `model_validate_json`. Invalid JSON raises
  `StructuredOutputError`, so the pipeline still retries once and then escalates.
- `gemini-embedding-2` has no `task_type`. Queries are prefixed `task: search result | query:` and
  documents `title: none | text:`, as Google's docs recommend. Vectors are truncated to 768 dims and
  normalized client-side. The `chunks.embedding` column is `vector(768)`.
- The SDK retries 429/5xx with exponential backoff (`HttpRetryOptions`). A 429 after the retries becomes a
  503, but a 400 (for example a bad key) is raised as a real error.
- Free-tier limits aren't published per model in the docs. `EVAL_PAUSE_S` paces the eval.
- Free-tier terms: Google may use prompts and responses to improve products, and humans may review them.
  Only public docs and the question are sent, never the email. Paid tier only for EEA/CH/UK users.

## 2026-12-02: initial backend

**Providers.** Claude (`claude-opus-5-5`) handles triage, answers, ticket drafts and the eval judge, through
`client.beta.messages.parse` with Pydantic schemas (structured outputs). Triage and drafts run at
`effort: low` and answers at `medium`. Server-side refusal fallbacks (`fallbacks: "default"`) are enabled.
Anthropic has no embeddings API, so embeddings use Voyage (`voyage-3.5`, 1024 dims). Both sit behind
`app/llm/provider.py`; `LLM_PROVIDER=fake` / `EMBEDDING_PROVIDER=fake` run everything offline for tests.

**Retries.** The SDKs retry 429, 5xx and timeouts with exponential backoff (`max_retries=2`). After that the
provider raises `ProviderUnavailable`, which the API turns into a friendly HTTP 503. A structured-output
failure (or refusal) is retried once, then the request is escalated with a ticket.

**Citations are chunk ids.** The model returns `cited_chunk_ids`, and the server builds citations from the
retrieved rows. The model never writes URLs, so it cannot invent them.

**FastAPI docs inline their code from `docs_src/`** through `{* ../../docs_src/... *}` and `{!...!}`
directives. Without resolving them, chunks contain almost no code. `load_markdown.py` inlines them (and
honours `ln[a:b]` line selection). Headings carry explicit anchors (`{ #path-params }`), which are used for
citation URLs like `/tutorial/path-params/#path-parameters-with-types`.

**Excluded pages:** release notes (1,061 of the original 2,313 chunks, mostly "bump X" lines that would
pollute retrieval), the LLM test page, banners, and people/management/translation/newsletter pages. Result:
1,091 chunks from 151 pages at commit `7249dc2`.

**Chunking.** Sections end at h2–h4 headings, fenced code is atomic, prose packs to ~650 tokens (max 800)
with ~100 tokens of prose overlap, and sections under 60 tokens merge into the previous chunk of the page.
14 chunks exceed 800 tokens. Each is a single code block, which the spec says must not be split.

**Eval isolation.** `run_eval.py` reads chunks from Postgres but keeps tickets and request logs in memory,
so eval runs don't skew the dashboard.

**Dashboard auth.** `/tickets` and `/stats` expose questions and optional emails, so they require an
`X-Admin-Token`. The Next.js dashboard should call them from server-side route handlers, so the token never
reaches the browser.

**Similarity threshold (0.62).** Measured with `gemini-embedding-2` at 768 dims: the top chunk for every
answerable eval question scores 0.71–0.82, and the 6th chunk at least 0.66. Off-topic questions (recipes,
Spring Boot) score about 0.58. Questions the docs can't answer (`magic_cache`, "max concurrent requests") still
score about 0.70, the same as real answers, so the threshold can't catch them. It only filters noise. The
answer step (`answerable=false`, citation checks) is what escalates them, and the eval confirms it does.

**Multi-part questions.** One embedding of "how do I protect an endpoint, and how do I test it?" filled the
top 6 with security pages. Triage now also returns up to 3 `search_queries`, one per part (no extra LLM
call). Each is embedded in the same API request and searched separately, and the results are interleaved, so
every part gets chunks in the context.

**Eval noise.** multi-01 flips between answered and escalated across identical runs, because the model has
to judge whether combining a security page and a testing page "fully answers" the question. The baseline
check allows a one-case drop (`TOLERANCE = 0.07`) so CI flags real regressions, not this noise.

**Frontend.** The chat page calls a same-origin route handler (`/api/ask`) that proxies to the backend,
so the backend URL stays server-side and no CORS setup is needed in production. The dashboard is behind a
password page; the session cookie is an HMAC of the password keyed with `ADMIN_TOKEN`, and every Server
Action re-checks it. Next.js 16.5 prerenders by default (Cache Components), so pages that read cookies keep
a static shell and stream the session-dependent part behind `<Suspense>`.

**Email validation.** The backend now rejects emails without a basic `x@y.z` shape (422). Swagger's default
`"string"` had been stored as a follow-up address on a ticket.

## Verified ingestion state (4 Dec 2026)

Checked directly in Supabase. Do not change these without asking the project owner.

- **Rows:** `chunks` has 1,091 rows (collection `fastapi`), and all 1,091 have embeddings. The 429 errors
  during the 2 Dec ingest left no gaps.
- **Embeddings:** Gemini `gemini-embedding-2`, truncated to **768** dims (`vector(768)`) and normalized.
  The same model and dimension (`EMBEDDING_MODEL`/`EMBEDDING_DIM`, defaults in `app/config.py`) are used
  for ingestion and for queries. Changing either means recreating the table and re-ingesting.
- **Code in chunks:** 581 chunks have ``` code blocks and 382 contain `from fastapi import`. None contain
  an unresolved `docs_src` include. Don't change how `load_markdown.py` resolves includes.
- **URLs:** citations map to `fastapi.tiangolo.com` with section anchors, e.g. `/tutorial/cors/#use-corsmiddleware`.
- **Indexes:**
  - `chunks_pkey (id)`
  - `chunks_collection_content_hash_key`: unique `(collection, content_hash)`, so re-ingesting can't duplicate rows.
  - `chunks_collection_idx (collection)`
  - `chunks_embedding_hnsw`: HNSW with `vector_cosine_ops`.
- **Sanity check:** a similarity search seeded with a CORS chunk returned only CORS sections, in a sensible
  order, scoring 0.80–0.87.

**Retrieval rules:**
- Search uses `<=>` (cosine distance, so the HNSW index is used), never `<->` or `<#>`.
- Similarity is `1 - (embedding <=> query)`.
- Search is always filtered by `collection`.
- Top-k is 6.

**Threshold calibration:** the threshold is config (`SIMILARITY_THRESHOLD`, currently 0.62). Chunk-to-chunk
scores (0.80–0.87 above) run higher than question-to-chunk scores, so they must not be used to set it.

The eval report now has a "top sim" column and a calibration table, grouped by expected outcome. Out-of-scope
cases get one probe search for this, because /ask skips retrieval for them. `request_log` also stores
`top_similarity` and `retrieved_chunk_ids` for every request, so real traffic can be used for calibration too.

First readings via /ask (4 Dec):

| Question | Outcome | Top similarity |
|---|---|---|
| CORS for a React frontend | answered, cites `/tutorial/cors/#use-corsmiddleware` | 0.764 |
| `fastapi.magic_cache` | escalated by the answer step (the API isn't in the docs) | 0.695 |
| nasi lemak recipe (probe) | out_of_scope | 0.576 |

Full eval on 7 Dec (27 cases, 0 errors, every score 100%, faithfulness 5.0):

| Expected outcome | n | Min top sim | Max top sim |
|---|---|---|---|
| answered | 17 | 0.730 | 0.842 |
| escalated | 6 | 0.565 | 0.722 |
| out_of_scope | 4 | 0.564 | 0.635 |

- 0.62 stays. Every answerable question clears it by at least 0.11.
- The greeting (talk-01, 0.635) and the prompt injection (inj-01, 0.625) score just above it. Triage refuses them
  before retrieval, so the threshold never decides them. Don't rely on the threshold for out-of-scope requests.
- The eval needs `EVAL_PAUSE_S=15` on the free tier: `gemini-3.5-flash-lite` allows 15 requests per minute, and
  each case makes about 3 calls. Without the pause, 9 of 27 cases failed with 429 errors. Set the same value as
  the `EVAL_PAUSE_S` repository variable for CI.

**Null headings:**
- 155 intro chunks had `heading = NULL`. They were backfilled with the page title.
- Ingest now stores `heading or title`. The content hash and the embedded text still use the original heading,
  so re-ingesting re-embeds nothing.
- `db/schema.sql` carries idempotent migrations for this and for the new `request_log` columns.

## 2026-12-07: deployed (free tiers)

- **Backend:** Render free web service `ai-support-desk-api`, defined in `render.yaml` (Infrastructure as Code).
  Secrets are `sync: false`, so they're entered in Render's dashboard and never committed. It sleeps after 15
  minutes idle, and the first request then takes about 50 s, which is why the frontend waits 90 s and
  `/api/ask` has `maxDuration = 120`.
- **Frontend:** Vercel Hobby, root directory `frontend/`. It needs `BACKEND_URL`, `ADMIN_TOKEN` and
  `DASHBOARD_PASSWORD`, and nothing else. The Gemini key and DB URL stay on the backend only.
- **CORS_ORIGINS** on Render is the Vercel origin. A preflight from the Vercel origin is allowed and one from any
  other origin gets no `Access-Control-Allow-Origin`. The chat doesn't depend on it (Vercel calls Render
  server-side), so it's a backstop.
- **Smoke tests on the live URLs:**
  - `/health` returns 200.
  - The CORS question is answered and cites `/tutorial/cors/#use-corsmiddleware`.
  - "how do i delete FastAPI" is escalated (uninstalling isn't in the docs).
  - Greetings get the fixed reply.
  - `/dashboard` without a session redirects to `/login` with no data in the HTML.
  - `/stats` without the token returns 401.
- Local dev and production share one Supabase database, so the dashboard counts include local testing.

## 2026-12-08: rate limiting on /ask

Each question costs about 1 embedding request and 2–3 LLM calls on the free tier, so a public demo can be
drained by one script.

**Limits** (`app/ratelimit.py`, all config, 0 disables):
- 5 per minute and 40 per rolling 24 h per visitor.
- 300 per rolling 24 h in total. This keeps embeddings well under the 1,000/day quota, with room left for the
  CI eval.

**Behaviour:**
- A limited request gets 429 with a friendly message and `Retry-After`.
- Rejected requests don't count against the allowance.
- The eval calls the pipeline directly, so it's never limited.

**Who is "a visitor":** every chat request reaches Render from Vercel's server, so keying on the connecting IP
would put all visitors in one bucket.
- The Vercel proxy forwards the visitor's IP (Vercel sets `x-real-ip` and overwrites client-sent values) as
  `X-Client-IP`.
- The backend trusts that header only together with the admin token, so a direct caller can't rotate fake IPs.
- Direct callers are keyed by the last `X-Forwarded-For` hop.

**In-memory on purpose:**
- Render free runs one instance, so there's no need for Redis.
- Counters reset when the instance sleeps, which only happens after 15 idle minutes.
- Scaling to several instances would need a shared counter, for example Redis or a Postgres table.

## Open items

- Add `GEMINI_API_KEY` / `DATABASE_URL` as GitHub secrets and `EVAL_PAUSE_S=15` as a variable so the CI eval runs.
- Phase 2: n8n email → /triage.

## Small talk (2026-12-03)
"hello" used to get the bare refusal, which read as cold. Triage now sets `small_talk` when the whole
message is a greeting/thanks/small talk; the pipeline then returns a fixed friendly intro (not
model-generated, so it can't be ungrounded). Outcome stays `out_of_scope`, so the API contract and
stats don't change. A greeting plus a real question is still answered (eval case talk-02).
