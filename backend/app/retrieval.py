"""Embed the question and search one collection. Chunks under the threshold are dropped."""

from app.db import Store
from app.llm.provider import Embedder
from app.schemas import RetrievedChunk


def retrieve(
    question: str,
    collection: str,
    *,
    store: Store,
    embedder: Embedder,
    top_k: int,
    threshold: float,
) -> list[RetrievedChunk]:
    [query_vec] = embedder.embed([question], kind="query")
    hits = store.search(collection, query_vec, top_k)
    return [h for h in hits if h.similarity >= threshold]
