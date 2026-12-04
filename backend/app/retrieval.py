"""Embed the question (or its sub-queries) and search one collection. Chunks under the threshold are dropped.

Multi-part questions ("how do I protect an endpoint, and how do I test it?") arrive as several search
queries from triage. One search for the whole question tends to fill top-k with the dominant topic, so
each query is searched separately and the results are interleaved: every part gets its best chunks in.
"""

from dataclasses import dataclass

from app.db import Store
from app.llm.provider import Embedder
from app.schemas import RetrievedChunk


@dataclass
class Retrieval:
    chunks: list[RetrievedChunk]  # above the threshold, interleaved, at most top_k
    # Best score over all hits, including ones below the threshold. Logged and reported for calibration.
    top_similarity: float | None


def retrieve(
    queries: list[str],
    collection: str,
    *,
    store: Store,
    embedder: Embedder,
    top_k: int,
    threshold: float,
) -> Retrieval:
    vectors = embedder.embed(queries, kind="query")  # one API call for all queries
    raw = [store.search(collection, vec, top_k) for vec in vectors]
    top = max((h.similarity for hits in raw for h in hits), default=None)
    per_query = [[h for h in hits if h.similarity >= threshold] for hits in raw]
    return Retrieval(chunks=_interleave(per_query, top_k), top_similarity=top)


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
