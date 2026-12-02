"""Grounded answer generation with citations mapped from chunk ids (never model-written URLs)."""

from app.llm.provider import LLM, LLMResult
from app.prompts import ANSWER_SYSTEM, format_chunks, wrap_question
from app.schemas import Citation, GeneratedAnswer, RetrievedChunk


def generate_answer(question: str, chunks: list[RetrievedChunk], *, llm: LLM, product: str) -> LLMResult:
    return llm.structured(
        system=ANSWER_SYSTEM.format(product=product),
        user=f"{format_chunks(chunks)}\n\n{wrap_question(question)}",
        schema=GeneratedAnswer,
        effort="medium",
    )


def citations_for(answer: GeneratedAnswer, chunks: list[RetrievedChunk]) -> list[Citation]:
    """Keep only ids that were actually retrieved; dedupe by (url, heading), preserve order."""
    by_id = {c.id: c for c in chunks}
    seen: set[tuple[str, str | None]] = set()
    out: list[Citation] = []
    for cid in answer.cited_chunk_ids:
        c = by_id.get(cid)
        if c is None or (c.url, c.heading) in seen:
            continue
        seen.add((c.url, c.heading))
        out.append(Citation(title=c.title, url=c.url, heading=c.heading))
    return out
