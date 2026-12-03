"""Embed the question (or its sub-queries) and search one collection. Chunks under the threshold are dropped.

Multi-part questions ("how do I protect an endpoint, and how do I test it?") arrive as several search
queries from triage. One search for the whole question tends to fill top-k with the dominant topic, so
each query is searched separately and the results are interleaved: every part gets its best chunks in.
"""

from app.db import Store
from app.llm.provider import Embedder
from app.schemas import RetrievedChunk


def retrieve(
    queries: list[str],
    collection: str,
    *,
    store: Store,
    embedder: Embedder,
    top_k: int,
    threshold: float,
) -> list[RetrievedChunk]:
    vectors = embedder.embed(queries, kind="query")  # one API call for all queries
    per_query = [
        [h for h in store.search(collection, vec, top_k) if h.similarity >= threshold]
        for vec in vectors
    ]
    return _interleave(per_query, top_k)


def _interleave(lists: list[list[RetrievedChunk]], limit: int) -> list[RetrievedChunk]:
    """Round-robin over ranked lists, skipping duplicates, until `limit` chunks are collected."""
    out: list[RetrievedChunk] = []
    seen: set[int] = set()
    for rank in range(max((len(x) for x in lists), default=0)):
        for hits in lists:
            if rank < len(hits) and hits[rank].id not in seen:
                seen.add(hits[rank].id)
                out.append(hits[rank])
                if len(out) == limit:
                    return out
    return out
