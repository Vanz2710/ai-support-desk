"""API and LLM structured-output schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["how_to", "bug_report", "feature_request", "account_or_billing", "other"]
Urgency = Literal["low", "normal", "high"]
Outcome = Literal["answered", "escalated", "out_of_scope"]
TicketStatus = Literal["open", "in_progress", "resolved"]


# ---------- API ----------

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    collection: str = "fastapi"
    # Shape check only (something@domain.tld); the frontend applies the same rule.
    email: str | None = Field(default=None, max_length=320, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Citation(BaseModel):
    title: str
    url: str
    heading: str | None = None


class Triage(BaseModel):
    category: Category
    urgency: Urgency


class AskResponse(BaseModel):
    outcome: Outcome
    answer: str | None
    citations: list[Citation]
    triage: Triage
    ticket_id: str | None
    latency_ms: int


class Ticket(BaseModel):
    id: str
    created_at: datetime
    status: TicketStatus
    category: Category
    urgency: Urgency
    question: str
    summary: str
    draft_reply: str
    user_email: str | None = None
    retrieved_chunk_ids: list[int] = []


class TicketUpdate(BaseModel):
    status: TicketStatus | None = None
    draft_reply: str | None = None


class Stats(BaseModel):
    total_requests: int
    answered: int
    escalated: int
    out_of_scope: int
    auto_resolution_rate: float  # answered / (answered + escalated)
    open_tickets: int
    by_category: dict[str, int]
    avg_latency_ms: float | None


# ---------- Retrieval ----------

class RetrievedChunk(BaseModel):
    id: int
    collection: str
    title: str
    url: str
    heading: str | None
    content: str
    similarity: float


# ---------- LLM structured outputs ----------

class TriageResult(BaseModel):
    """Output of the triage call."""

    in_scope: bool = Field(description="True if the request concerns the product (FastAPI) or its support.")
    small_talk: bool = Field(
        default=False,
        description="True only if the whole message is a greeting, thanks, goodbye or 'how are you'-style "
                    "small talk with no actual question.",
    )
    category: Category
    urgency: Urgency
    search_queries: list[str] = Field(
        default_factory=list,
        description="Only for questions with several distinct parts: one standalone documentation search "
                    "query per part (at most 3). Empty for single-topic questions.",
    )


class GeneratedAnswer(BaseModel):
    """Output of the answer call. Citations are chunk ids, never free-text URLs."""

    answerable: bool = Field(description="False if the provided documentation does not fully answer the question.")
    answer: str = Field(description="Markdown answer using only the documentation. Empty if not answerable.")
    cited_chunk_ids: list[int] = Field(description="Ids of the documentation chunks that support the answer.")


class TicketDraft(BaseModel):
    """Output of the ticket-drafting call."""

    summary: str = Field(description="One or two sentences for the support agent.")
    draft_reply: str = Field(description="Reply a human agent can edit and send. No invented policies or APIs.")


class FaithfulnessVerdict(BaseModel):
    """Output of the LLM-as-a-judge call used by the eval."""

    score: int = Field(ge=1, le=5)
    unsupported_claims: list[str]
