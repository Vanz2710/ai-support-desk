"""Create escalation tickets with an LLM-drafted summary and reply."""

from datetime import UTC, datetime

from app.db import Store, new_ticket_id
from app.llm.provider import LLM, LLMResult, ProviderUnavailable, StructuredOutputError
from app.prompts import TICKET_SYSTEM, format_chunks, wrap_question
from app.schemas import RetrievedChunk, Ticket, TicketDraft, TriageResult

FALLBACK_REPLY = (
    "Thanks for reaching out. We could not answer this automatically, so a member of our team "
    "will review your request and follow up."
)


def create_ticket(
    question: str,
    triage: TriageResult,
    chunks: list[RetrievedChunk],
    *,
    email: str | None,
    llm: LLM,
    store: Store,
    product: str,
) -> tuple[Ticket, LLMResult | None]:
    """Draft and store a ticket. If drafting fails, store the ticket anyway with a safe fallback."""
    draft_result: LLMResult | None = None
    try:
        user = wrap_question(question)
        if chunks:
            user = f"{format_chunks(chunks)}\n\n{user}"
        draft_result = llm.structured(
            system=TICKET_SYSTEM.format(product=product), user=user, schema=TicketDraft, effort="low"
        )
        draft: TicketDraft = draft_result.parsed  # type: ignore[assignment]
    except (StructuredOutputError, ProviderUnavailable):
        draft = TicketDraft(summary=question[:300], draft_reply=FALLBACK_REPLY)

    ticket = Ticket(
        id=new_ticket_id(),
        created_at=datetime.now(UTC),
        status="open",
        category=triage.category,
        urgency=triage.urgency,
        question=question,
        summary=draft.summary,
        draft_reply=draft.draft_reply,
        user_email=email,
        retrieved_chunk_ids=[c.id for c in chunks],
    )
    return store.create_ticket(ticket), draft_result
