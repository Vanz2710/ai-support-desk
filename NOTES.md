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

## Open items

- Deploy (Render + Vercel), and add `GEMINI_API_KEY` / `DATABASE_URL` as GitHub secrets so the CI eval runs.
- Rate limiting on `/ask` before going public (each request costs several LLM calls).
- Phase 2: n8n email → /triage.

## Small talk (2026-12-03)
"hello" used to get the bare refusal, which read as cold. Triage now sets `small_talk` when the whole
message is a greeting/thanks/small talk; the pipeline then returns a fixed friendly intro (not
model-generated, so it can't be ungrounded). Outcome stays `out_of_scope`, so the API contract and
stats don't change. A greeting plus a real question is still answered (eval case talk-02).
