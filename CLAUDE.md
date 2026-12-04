# AI Support Desk — Project Spec

## What this is
An AI support desk for a software product. Users ask questions; the system:
1. **Answers** from the product's documentation using RAG, with citations.
2. **Triages** every request (category, urgency) as structured JSON.
3. **Escalates** to a human by creating a ticket (summary + drafted reply) when it cannot answer
   confidently or the request needs a person.
4. **Reports** volume, auto-resolution rate, escalations and common topics on a dashboard.

First knowledge base: the public **FastAPI documentation** (developer support for FastAPI users).
The engine is collection-based so more knowledge bases can be added later (e.g. n8n docs, a client's FAQ).

## Non-negotiable rules
1. **Grounded answers only.** Answer only from retrieved chunks. If the context does not contain the
   answer, do not guess — escalate (create a ticket) and tell the user a human will follow up.
2. **Cite every answer** (doc title, URL, heading).
3. **Never invent API names, parameters or code** that are not in the retrieved docs.
4. **No secrets in code.** Keys and DB URLs from environment variables only; `.env` is gitignored;
   `.env.example` lists variable names with empty values.
5. **Minimal data.** Store questions and tickets, but no personal data beyond an optional email the
   user enters for follow-up.

## Stack
- Backend: Python 3.11+, FastAPI, Pydantic v2
- Database: Supabase Postgres + pgvector (chunks, tickets, request logs)
- LLM + embeddings: behind `llm/provider.py` so the provider can be swapped (env-configured).
  Default: Gemini free tier — `gemini-3.5-flash-lite` (LLM) and `gemini-embedding-2` at 768 dims
  (embeddings). Ingestion and queries must use the same embedding model and dimension.
- Frontend: Next.js (App Router) + TypeScript + Tailwind — chat page + agent dashboard
- Automation (phase 2): n8n — email inbox → /triage → reply or ticket
- Deploy: backend on Render, frontend on Vercel
- CI: GitHub Actions — lint, unit tests, evaluation suite on every PR

## Repository layout
```
backend/
  app/
    main.py             # /health, /ask, /tickets, /stats (admin token on the last two)
    pipeline.py         # /ask flow: triage -> refuse | retrieve -> answer | ticket -> log
    retrieval.py        # embed query, vector search per collection, similarity threshold
    triage.py           # category + urgency classification (structured output)
    generation.py       # answer with citations (structured output, cites chunk ids)
    tickets.py          # create tickets with drafted summary + reply
    prompts.py          # system prompts; user text passed as delimited data
    db.py               # Store: Postgres+pgvector, in-memory for tests
    collections.py      # reads ingest/collections.yaml
    config.py           # env settings
    llm/provider.py     # Gemini (default, free tier); Anthropic/Voyage optional; fakes for tests
    schemas.py
  pyproject.toml
  ingest/
    collections.yaml    # one entry per knowledge base (name, source path/repo, licence, base URL)
    load_markdown.py    # read docs, strip front-matter, keep headings
    chunk.py            # heading-aware chunks with metadata
    embed_and_store.py  # idempotent upsert by chunk hash
  tests/
db/
  schema.sql            # run once in Supabase
eval/
  questions.jsonl
  run_eval.py
  baseline.json         # guarded metrics; CI compares against it
  report.md
frontend/
SOURCES.md
AI_REVIEW_LOG.md
NOTES.md
```

## Data model (Supabase)
- `chunks(id, collection, doc_path, title, url, heading, content, embedding vector(768), content_hash, ingested_at)`
  — `heading` falls back to the page title for intro sections; unique `(collection, content_hash)`;
  HNSW index on `embedding` with `vector_cosine_ops`
- `tickets(id, created_at, status[open|in_progress|resolved], category, urgency, question, summary,
  draft_reply, user_email null, retrieved_chunk_ids)`
- `request_log(id, created_at, collection, category, outcome[answered|escalated|out_of_scope],
  latency_ms, input_tokens, output_tokens, retrieved_chunk_ids, top_similarity)`

## API contract
`POST /ask` → `{ "question": string, "collection": "fastapi", "email": string|null }`

Response:
```json
{
  "outcome": "answered | escalated | out_of_scope",
  "answer": "string|null",
  "citations": [{ "title": "string", "url": "string", "heading": "string|null" }],
  "triage": { "category": "how_to | bug_report | feature_request | account_or_billing | other",
              "urgency": "low | normal | high" },
  "ticket_id": "string|null",
  "latency_ms": 0
}
```
- `answered`: grounded answer with ≥1 citation.
- `escalated`: in scope but not answerable from docs, or a bug report / account issue → ticket created.
- `out_of_scope`: unrelated to the product → polite refusal, no ticket.

`GET /tickets`, `PATCH /tickets/{id}` — for the dashboard. `GET /stats` — counts for the dashboard.

## Retrieval
- Heading-aware chunks, ~500–800 tokens, ~100-token overlap; code blocks never split mid-block.
- Top-k = 6, cosine similarity, always filtered by collection. Below threshold → escalate.
- Use the cosine distance operator `<=>` (matches the HNSW `vector_cosine_ops` index); never `<->` or `<#>`.
  similarity = 1 - (embedding <=> query_embedding).
- The threshold is config (`SIMILARITY_THRESHOLD`), calibrated from question-to-chunk scores in the eval
  report — never from chunk-to-chunk scores, which run high.

## Error handling
- LLM/embedding timeout or 429: retry with exponential backoff (max 2), then HTTP 503 with a friendly message.
- Structured-output parse failure: retry once, then escalate with a ticket (never return an unparsed answer).
- Log every request to `request_log`.

## Evaluation (core portfolio feature)
`eval/questions.jsonl`: `{ id, question, expected_outcome, expected_category, expected_facts[], expected_url_contains, notes }`

`run_eval.py` scores:
1. Outcome match (deterministic)
2. Category match (deterministic)
3. Fact coverage — every `expected_facts` string appears in the answer (deterministic)
4. Citation correctness — a citation URL contains `expected_url_contains` (deterministic)
5. Faithfulness — LLM-as-a-judge, 1–5, every claim supported by retrieved chunks

Writes `eval/report.md`. CI fails if outcome accuracy or citation correctness drops below baseline.

## Working rules for the coding agent
- Small commits; tests with every feature.
- Never weaken a grounding rule to pass an eval — fix retrieval, chunking or the prompt.
- Log caught agent mistakes in AI_REVIEW_LOG.md (what happened, why wrong, rule added).
