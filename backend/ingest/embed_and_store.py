"""Ingest one collection: load -> chunk -> embed new chunks -> upsert -> delete stale ones.

Idempotent: chunks are keyed by (collection, content_hash), so re-running only embeds what changed.

    cd backend
    python -m ingest.embed_and_store --collection fastapi            # needs DATABASE_URL, VOYAGE_API_KEY
    python -m ingest.embed_and_store --collection fastapi --dry-run  # stats only, no API calls
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from app.collections import COLLECTIONS_FILE, load_collections
from app.config import get_settings
from app.db import ChunkRecord, Store, make_store
from app.llm.provider import Embedder, ProviderUnavailable, get_embedder
from ingest.chunk import Chunk, approx_tokens, chunk_document
from ingest.load_markdown import load_collection

REPO_ROOT = Path(__file__).resolve().parents[2]


def git_commit(repo_dir: Path) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
                             capture_output=True, text=True, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def record_commit(collection: str, commit: str, path: Path = COLLECTIONS_FILE) -> None:
    """Update `ingested_commit:` for one collection in place, keeping comments."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    current = None
    for i, line in enumerate(lines):
        top = re.match(r"^([A-Za-z0-9_-]+):\s*$", line)
        if top:
            current = top.group(1)
        elif current == collection and re.match(r"^\s+ingested_commit:", line):
            indent = line[: len(line) - len(line.lstrip())]
            lines[i] = f"{indent}ingested_commit: {commit}\n"
    path.write_text("".join(lines), encoding="utf-8")


def embedding_text(c: Chunk) -> str:
    heading = f" — {c.heading}" if c.heading else ""
    return f"{c.title}{heading}\n\n{c.content}"


def chunk_collection(name: str, cfg: dict) -> tuple[list[Chunk], str | None]:
    repo_dir = REPO_ROOT / cfg["source_dir"]
    if not repo_dir.is_dir():
        sys.exit(f"Source not found: {repo_dir}\nClone it first, see SOURCES.md.")
    docs = load_collection(repo_dir, docs_glob=cfg["docs_glob"], docs_root=cfg["docs_root"],
                           base_url=cfg["base_url"], exclude=cfg.get("exclude"))
    chunks = [c for d in docs for c in chunk_document(d)]
    # Identical text in two places (e.g. repeated notes) would collide on the hash: keep the first.
    unique: dict[str, Chunk] = {}
    for c in chunks:
        unique.setdefault(c.content_hash, c)
    return list(unique.values()), git_commit(repo_dir)


def _embed_with_backoff(embedder: Embedder, texts: list[str], retries: int = 3, wait_s: float = 65.0):
    """Free-tier quotas are per minute: on a rate limit, wait for the window to reset and retry."""
    for attempt in range(retries + 1):
        try:
            return embedder.embed(texts, kind="document")
        except ProviderUnavailable:
            if attempt == retries:
                raise
            print(f"  rate limited; waiting {wait_s:.0f}s (attempt {attempt + 1}/{retries})", flush=True)
            time.sleep(wait_s)


def ingest(name: str, chunks: list[Chunk], *, store: Store, embedder: Embedder,
           batch: int = 80, pause_s: float = 0.0) -> dict:
    existing = store.existing_hashes(name)
    new = [c for c in chunks if c.content_hash not in existing]
    added = 0
    for i in range(0, len(new), batch):
        if i and pause_s:
            time.sleep(pause_s)  # stay under free-tier texts-per-minute limits
        part = new[i : i + batch]
        vectors = _embed_with_backoff(embedder, [embedding_text(c) for c in part])
        added += store.upsert_chunks([
            ChunkRecord(collection=name, doc_path=c.doc_path, title=c.title, url=c.cite_url,
                        # Intro sections have no sub-heading: store the page title. The hash and the
                        # embedded text keep heading=None, so existing chunks are not re-embedded.
                        heading=c.heading or c.title, content=c.content, content_hash=c.content_hash,
                        embedding=v)
            for c, v in zip(part, vectors, strict=True)
        ])
        print(f"  embedded {min(i + batch, len(new))}/{len(new)}", flush=True)
    removed = store.delete_missing(name, {c.content_hash for c in chunks})
    return {"total": len(chunks), "added": added, "unchanged": len(chunks) - len(new), "removed": removed}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--collection", required=True)
    parser.add_argument("--dry-run", action="store_true", help="Load and chunk only; print stats.")
    parser.add_argument("--batch", type=int, default=80, help="Texts per embedding request.")
    parser.add_argument("--pause", type=float, default=None,
                        help="Seconds between batches (default: 61 for the Gemini free tier, else 0).")
    args = parser.parse_args()

    collections = load_collections()
    if args.collection not in collections:
        sys.exit(f"Unknown collection {args.collection!r}. Known: {', '.join(collections)}")
    cfg = collections[args.collection]

    chunks, commit = chunk_collection(args.collection, cfg)
    sizes = sorted(approx_tokens(c.content) for c in chunks)
    print(f"{args.collection}: {len(chunks)} chunks from {len({c.doc_path for c in chunks})} docs "
          f"@ {commit or 'unknown commit'}")
    if sizes:
        print(f"  tokens ~ min {sizes[0]}, median {sizes[len(sizes) // 2]}, max {sizes[-1]}")
    print("  largest docs:", Counter(c.doc_path for c in chunks).most_common(3))
    if args.dry_run:
        return

    settings = get_settings()
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set; refusing to ingest into the in-memory store.")
    store = make_store(settings.database_url)
    try:
        pause = args.pause if args.pause is not None else (61.0 if settings.embedding_provider == "gemini" else 0.0)
        result = ingest(args.collection, chunks, store=store, embedder=get_embedder(settings),
                        batch=args.batch, pause_s=pause)
    finally:
        if hasattr(store, "close"):
            store.close()
    print(f"  done: {result}")
    if commit:
        record_commit(args.collection, commit)
        print(f"  recorded ingested_commit={commit} in {COLLECTIONS_FILE.name}")


if __name__ == "__main__":
    main()
