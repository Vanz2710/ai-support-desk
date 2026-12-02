# Knowledge base sources

## Collection 1: `fastapi`
- Source: the FastAPI GitHub repository, English docs folder — https://github.com/fastapi/fastapi (folder `docs/en/docs/`)
- Public site (for citation URLs): https://fastapi.tiangolo.com/
- Licence: confirm in the repo's `LICENSE` file before ingesting (FastAPI is MIT-licensed at the time of writing).
  Keep the licence notice in `collections.yaml` and the README.
- How to get it:
  ```
  git clone --depth 1 https://github.com/fastapi/fastapi.git sources/fastapi
  ```
  Ingest only `sources/fastapi/docs/en/docs/**/*.md`.
- URL mapping: `docs/en/docs/tutorial/path-params.md` → `https://fastapi.tiangolo.com/tutorial/path-params/`
  (drop `.md`, add trailing slash; `index.md` maps to its folder). Verify a few by opening them.
- Record the git commit hash you ingested in `collections.yaml` so answers can be traced to a version.

## Later collections (optional)
- `n8n` — n8n documentation (check its licence first; some docs repos use non-MIT licences).
- `supabase` — Supabase docs (check licence).
- A small client FAQ, only with the client's written permission.
