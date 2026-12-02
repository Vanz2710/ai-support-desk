"""Classify a request: in scope?, category, urgency."""

from app.llm.provider import LLM, LLMResult
from app.prompts import TRIAGE_SYSTEM, wrap_question
from app.schemas import TriageResult


def triage(question: str, *, llm: LLM, product: str) -> LLMResult:
    return llm.structured(
        system=TRIAGE_SYSTEM.format(product=product),
        user=wrap_question(question),
        schema=TriageResult,
        effort="low",
    )
