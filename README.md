# AI Support Desk

An AI support desk for developer questions about **FastAPI**. It answers from the official documentation
with citations, triages every request, escalates to a human ticket when it can't answer confidently,
and reports volume and auto-resolution on a dashboard. Answer quality is measured by an evaluation suite
that runs in CI.

> Status: backend, ingestion and eval are in place. Latest eval: 25/25 outcomes, 100% citation correctness,
> faithfulness 5.0/5 (see [eval/report.md](eval/report.md)). The Next.js chat page and agent dashboard
> run locally; deployment is next.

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
| `POST` | `/ask` | `{question, collection, email?}` → outcome, answer, citations, triage, ticket_id, latency_ms |
| `GET` | `/tickets?status=` | admin token |
| `PATCH` | `/tickets/{id}` | `{status?, draft_reply?}`, admin token |
| `GET` | `/stats` | admin token |

## Licences

FastAPI documentation © Sebastián Ramírez, used under the
[MIT License](https://github.com/fastapi/fastapi/blob/master/LICENSE). Answers link back to
fastapi.tiangolo.com.
