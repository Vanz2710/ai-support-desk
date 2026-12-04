"""The /ask flow: triage -> (refuse | retrieve -> answer | ticket) -> log.

Grounding rules enforced here, not only in the prompt:
- no retrieved chunk above the threshold -> escalate
- model says not answerable, or cites no chunk that was actually retrieved -> escalate
- structured output fails twice -> escalate (never return unparsed text)
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from app.db import LogEntry, Store
from app.generation import citations_for, generate_answer
from app.llm.provider import LLM, Embedder, LLMResult, StructuredOutputError
from app.retrieval import retrieve
from app.schemas import AskRequest, AskResponse, GeneratedAnswer, RetrievedChunk, Triage, TriageResult
from app.tickets import create_ticket
from app.triage import triage

OUT_OF_SCOPE_MESSAGE = (
    "Sorry, I can only help with questions about {product}. "
    "Please ask something about using {product}."
)
# Fixed text (not model-generated), so a greeting can never produce an ungrounded answer.
SMALL_TALK_MESSAGE = (
    "Hi! I'm the {product} support assistant. Ask me how to do something in {product} "
    "(for example, how to add CORS or return a 404 error) and I'll answer from the official "
    "documentation, with links. If I can't answer, I'll pass your question to the support team."
)
ESCALATED_MESSAGE = (
    "I couldn't answer this confidently from the documentation, so I've created a ticket. "
    "A member of the support team will follow up."
)
TICKET_CATEGORIES = {"bug_report", "feature_request", "account_or_billing"}
MAX_SUB_QUERIES = 3  # each costs one embedding from the free-tier daily quota


@dataclass
class Deps:
    llm: LLM
    embedder: Embedder
    store: Store
    top_k: int
    threshold: float


@dataclass
class _Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, r: LLMResult | None) -> None:
        if r is not None:
            self.input_tokens += r.input_tokens
            self.output_tokens += r.output_tokens


@dataclass
class AskResult:
    """The API response plus internals the eval needs (retrieved chunks for the faithfulness judge)."""

    response: AskResponse
    chunks: list[RetrievedChunk]
    top_similarity: float | None = None


def _with_one_retry(fn):
    try:
        return fn()
    except StructuredOutputError:
        return fn()


def answer_question(req: AskRequest, product: str, deps: Deps) -> AskResult:
    start = time.perf_counter()
    usage = _Usage()
    chunks: list[RetrievedChunk] = []
    top_similarity: float | None = None

    def finish(outcome: str, tri: TriageResult, answer: str | None, citations=None, ticket_id=None) -> AskResult:
        latency_ms = int((time.perf_counter() - start) * 1000)
        deps.store.log_request(LogEntry(
            collection=req.collection, category=tri.category, outcome=outcome, latency_ms=latency_ms,
            input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
            retrieved_chunk_ids=[c.id for c in chunks], top_similarity=top_similarity,
        ))
        response = AskResponse(
            outcome=outcome, answer=answer, citations=citations or [],
            triage=Triage(category=tri.category, urgency=tri.urgency),
            ticket_id=ticket_id, latency_ms=latency_ms,
        )
        return AskResult(response=response, chunks=chunks, top_similarity=top_similarity)

    def escalate(tri: TriageResult) -> AskResult:
        ticket, draft = create_ticket(req.question, tri, chunks, email=req.email,
                                      llm=deps.llm, store=deps.store, product=product)
        usage.add(draft)
        return finish("escalated", tri, ESCALATED_MESSAGE, ticket_id=ticket.id)

    # 1. Triage
    try:
        tri_result = _with_one_retry(lambda: triage(req.question, llm=deps.llm, product=product))
        usage.add(tri_result)
        tri: TriageResult = tri_result.parsed  # type: ignore[assignment]
    except StructuredOutputError:
        return escalate(TriageResult(in_scope=True, category="other", urgency="normal"))

    if not tri.in_scope:
        message = SMALL_TALK_MESSAGE if tri.small_talk else OUT_OF_SCOPE_MESSAGE
        tri = TriageResult(in_scope=False, category="other", urgency=tri.urgency)
        return finish("out_of_scope", tri, message.format(product=product))

    # 2. Retrieve (also for tickets, so the human agent sees relevant doc pages)
    queries = [q for q in tri.search_queries[:MAX_SUB_QUERIES] if q.strip()] or [req.question]
    found = retrieve(queries, req.collection, store=deps.store, embedder=deps.embedder,
                     top_k=deps.top_k, threshold=deps.threshold)
    chunks, top_similarity = found.chunks, found.top_similarity

    if tri.category in TICKET_CATEGORIES or not chunks:
        return escalate(tri)

    # 3. Generate a grounded answer
    try:
        gen_result = _with_one_retry(lambda: generate_answer(req.question, chunks, llm=deps.llm, product=product))
    except StructuredOutputError:
        return escalate(tri)
    usage.add(gen_result)
    gen: GeneratedAnswer = gen_result.parsed  # type: ignore[assignment]

    citations = citations_for(gen, chunks)
    if not gen.answerable or not gen.answer.strip() or not citations:
        return escalate(tri)

    return finish("answered", tri, gen.answer, citations=citations)
