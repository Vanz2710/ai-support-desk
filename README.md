# AI Support Desk

An AI support desk for developer questions about **FastAPI**:
- It answers from the official documentation, with citations.
- It triages every request.
- It escalates to a human ticket, with a drafted reply, when it can't answer confidently.
- It reports volume and auto-resolution on an agent dashboard.

Answer quality is measured by an evaluation suite that gates CI.

**Live demo:** [ai-support-desk-tawny.vercel.app](https://ai-support-desk-tawny.vercel.app). The backend runs on
a free tier that sleeps when idle, so the first question can take up to a minute.

Questions to try:
- *"How do I enable CORS for a React frontend?"* Answered, with a link to the exact doc section.
- *"How do I use fastapi.magic_cache?"* That API doesn't exist, so instead of inventing an answer it opens a
  ticket for a human.
- *"Give me a nasi lemak recipe"* Politely refused as out of scope, with no ticket.

<img src="docs/chat.png" alt="Chat page: a CORS question answered from the FastAPI docs, with code and a link to the exact section" width="640">

The agent dashboard shows volume, auto-resolution and the escalation queue, where each ticket has an AI summary
and a drafted reply for a human to review:

<img src="docs/dashboard.png" alt="Agent dashboard: request KPIs, requests by category, and open tickets with AI summaries" width="800">

## Highlights

- **Grounded answers, enforced in code.** The model may only cite the IDs of chunks it was given. The server
  turns those IDs into links, so the model never writes a URL and can't invent one. An answer with no valid
  citation is escalated, not shown.
- **Evaluation as a feature.** There are 27 test questions: how-tos, hallucination traps, bug reports, out-of-scope
  requests, prompt injection and small talk. Four deterministic checks (outcome, category, facts, citation) are
  combined with an LLM-as-judge faithfulness score, and CI fails if accuracy drops below the committed baseline.
  Latest run: **27/27 outcomes, 100% citation correctness, faithfulness 5.0/5** ([eval/report.md](eval/report.md)).
- **Calibrated retrieval.** The similarity threshold (0.62) was set from measured question-to-chunk scores,
  recorded in the eval report. Every answerable question clears it by at least 0.11.
- **Prompt-injection resistant.** User text goes to the model as delimited data, never as instructions. This is
  covered by an eval case.
- **Built to run at $0.** It runs on the free tiers of Gemini, Supabase, Render and Vercel. Per-visitor and global
  rate limits stop one person from draining the daily model quota.
- **Secure by default.** The dashboard is behind a password. The admin token, the model key and the database URL
  never reach the browser. Secrets are kept out of git, including the deploy config (`render.yaml`).

## Tech stack

| Layer | Choice |
|---|---|
| API | Python, FastAPI, Pydantic v2 (structured LLM output validated against schemas) |
| Retrieval | Supabase Postgres + pgvector, HNSW index, cosine similarity, 1,091 heading-aware chunks |
| Models | Gemini `gemini-3.5-flash-lite` (triage, answers, drafts, judge), `gemini-embedding-2` at 768 dims. Swappable for Claude / Voyage via one env var |
| Frontend | Next.js (App Router), TypeScript, Tailwind: chat page and agent dashboard |
| Ops | GitHub Actions (lint, tests, eval gate), Render (API, `render.yaml`), Vercel (frontend) |

Design decisions and their reasoning are in [NOTES.md](NOTES.md). Mistakes the AI coding assistant made and how
they were caught are in [AI_REVIEW_LOG.md](AI_REVIEW_LOG.md).

## How a request flows

```
question ─► triage (in scope? category, urgency)
              ├─ out of scope ───────────────► polite refusal, no ticket
              ├─ bug / feature / billing ────► ticket (summary + drafted reply)
              └─ how-to ─► retrieve top-6 chunks (cosine ≥ 0.62; multi-part questions searched per part)
                             ├─ nothing relevant ─► ticket
                             └─ generate answer (structured output, cites chunk ids)
                                   ├─ not answerable / no valid citation ─► ticket
                                   └─ answered with citations
```

Grounding is enforced in code, not only in the prompt: the model cites **chunk ids**, and the server maps
them to title / URL / heading. An id that wasn't retrieved is dropped, and an answer with no valid citation
is escalated.

## Run it locally

First-time setup. Run each line separately. Skip the copy step if `backend/.env` already exists,
because it would overwrite your keys.

Windows (PowerShell):
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
Copy-Item .env.example .env    # first time only; then fill in the keys
```

macOS / Linux:
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp -n .env.example .env        # -n: never overwrite an existing .env
```

Every time:
```
pytest -q                      # offline tests, fake providers
uvicorn app.main:app --reload  # then open http://127.0.0.1:8000/docs
```

Frontend (second terminal, backend running):
```powershell
cd frontend
npm install
Copy-Item .env.example .env.local   # first time only; set BACKEND_URL, ADMIN_TOKEN, DASHBOARD_PASSWORD
npm run dev                          # chat at http://localhost:3000, dashboard at /dashboard
```

Required backend environment variables (see `backend/.env.example`):

| Variable | Purpose |
|---|---|
| `GEMINI_API_KEY` | Free tier. Answers, triage, ticket drafts and eval judge (`gemini-3.5-flash-lite`), plus embeddings (`gemini-embedding-2`, 768 dims) |
| `DATABASE_URL` | Supabase Postgres connection string (transaction pooler) |
| `ADMIN_TOKEN` | Shared secret for `/tickets` and `/stats` (`X-Admin-Token` header) |

Providers are swappable in `app/llm/provider.py`. Set `LLM_PROVIDER=anthropic` (Claude) or
`EMBEDDING_PROVIDER=voyage` to use the paid alternatives, with no code changes. Changing the embedding
size means changing `vector(N)` in `db/schema.sql` and re-ingesting.

**Privacy note:** on Gemini's free tier, Google may use prompts and responses to improve its products,
and human reviewers may read them. This project only sends public documentation and the user's question
to the model, never the optional email. The chat page tells users not to enter personal information.
Google's terms only allow paid services for users in the EEA, Switzerland and the UK.

## Set up the knowledge base

1. Run [`db/schema.sql`](db/schema.sql) once in the Supabase SQL editor.
2. Clone the docs (see [SOURCES.md](SOURCES.md)):
   `git clone --depth 1 https://github.com/fastapi/fastapi.git sources/fastapi`
3. Check the chunking: `python -m ingest.embed_and_store --collection fastapi --dry-run`
4. Ingest: `python -m ingest.embed_and_store --collection fastapi`
   This is idempotent: re-running only embeds changed chunks, removes stale ones and records the source commit
   in `ingest/collections.yaml`.

## Evaluation

```bash
cd backend
python ../eval/run_eval.py                    # writes eval/report.md
python ../eval/run_eval.py --update-baseline  # once you're happy with a run
```

It scores outcome, category, fact coverage, citation correctness and LLM-judged faithfulness over
[`eval/questions.jsonl`](eval/questions.jsonl), which includes hallucination traps, out-of-scope and
prompt-injection cases. CI fails a PR if outcome accuracy or citation correctness drops below
`eval/baseline.json`.

## API

| Method | Path | Notes |
|---|---|---|
| `GET` | `/health` | |
| `POST` | `/ask` | `{question, collection, email?}` → outcome, answer, citations, triage, ticket_id, latency_ms. Rate-limited: 429 with `Retry-After` |
| `GET` | `/tickets?status=` | admin token |
| `PATCH` | `/tickets/{id}` | `{status?, draft_reply?}`, admin token |
| `GET` | `/stats` | admin token |

## Deployment

- **Backend → Render (free).** Use New → Blueprint and pick this repo. [`render.yaml`](render.yaml) holds the build
  and start commands and the health check. Render asks for `GEMINI_API_KEY`, `DATABASE_URL`, `ADMIN_TOKEN` and
  `CORS_ORIGINS`, which are never stored in git.
- **Frontend → Vercel (Hobby).** Import the repo with root directory `frontend`, and set `BACKEND_URL`,
  `ADMIN_TOKEN` and `DASHBOARD_PASSWORD`. The chat page calls the backend through a server-side proxy, so the
  backend URL and the token stay off the browser.
- **CI eval:** add `GEMINI_API_KEY` and `DATABASE_URL` as GitHub Actions secrets, and `EVAL_PAUSE_S=15` as a
  variable to stay under the free-tier rate limit.

## Licences

FastAPI documentation © Sebastián Ramírez, used under the
[MIT License](https://github.com/fastapi/fastapi/blob/master/LICENSE). Answers link back to
fastapi.tiangolo.com.
