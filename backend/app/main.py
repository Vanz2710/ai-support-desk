"""HTTP API: /health, /ask, /tickets, /stats."""

from __future__ import annotations

import logging
import secrets
import uuid
from functools import lru_cache

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.collections import product_name
from app.config import get_settings
from app.db import Store, make_store
from app.llm.provider import ProviderUnavailable, get_embedder, get_llm
from app.pipeline import Deps, answer_question
from app.ratelimit import RateLimiter, client_key
from app.schemas import AskRequest, AskResponse, Stats, Ticket, TicketStatus, TicketUpdate

log = logging.getLogger("support_desk")

app = FastAPI(title="AI Support Desk", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Admin-Token"],
)


@lru_cache
def get_store() -> Store:
    return make_store(get_settings().database_url)


@lru_cache
def get_deps() -> Deps:
    s = get_settings()
    return Deps(llm=get_llm(s), embedder=get_embedder(s), store=get_store(),
                top_k=s.top_k, threshold=s.similarity_threshold)


@lru_cache
def get_limiter() -> RateLimiter:
    s = get_settings()
    return RateLimiter(s.rate_limit_per_minute, s.rate_limit_per_day, s.rate_limit_global_per_day)


_LIMIT_MESSAGES = {
    "minute": "You're asking questions very quickly. Please wait a moment and try again.",
    "day": "You've reached today's question limit for this demo. Please come back tomorrow.",
    "global": "The demo has reached its daily question limit. Please come back tomorrow.",
}


def enforce_rate_limit(request: Request, limiter: RateLimiter = Depends(get_limiter)) -> None:
    decision = limiter.check(client_key(request, get_settings().admin_token))
    if not decision.allowed:
        log.info("rate limited (%s)", decision.reason)
        raise HTTPException(status_code=429, detail=_LIMIT_MESSAGES[decision.reason],
                            headers={"Retry-After": str(decision.retry_after_s)})


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Dashboard endpoints expose tickets (incl. emails): require the shared admin token."""
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN is not configured")
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="Invalid admin token")


@app.exception_handler(ProviderUnavailable)
async def provider_unavailable(_, exc: ProviderUnavailable):
    log.warning("provider unavailable: %s", exc)
    return JSONResponse(
        status_code=503,
        content={"detail": "The assistant is busy right now. Please try again in a minute."},
    )


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


# Sync endpoint: FastAPI runs it in a threadpool, so blocking SDK/DB calls don't block the event loop.
@app.post("/ask", response_model=AskResponse, dependencies=[Depends(enforce_rate_limit)])
def ask(req: AskRequest, deps: Deps = Depends(get_deps)) -> AskResponse:
    product = product_name(req.collection)
    if product is None:
        raise HTTPException(status_code=404, detail=f"Unknown collection: {req.collection}")
    return answer_question(req, product, deps).response


@app.get("/tickets", response_model=list[Ticket], dependencies=[Depends(require_admin)])
def list_tickets(status: TicketStatus | None = None, store: Store = Depends(get_store)) -> list[Ticket]:
    return store.list_tickets(status)


@app.patch("/tickets/{ticket_id}", response_model=Ticket, dependencies=[Depends(require_admin)])
def update_ticket(ticket_id: uuid.UUID, update: TicketUpdate, store: Store = Depends(get_store)) -> Ticket:
    ticket = store.update_ticket(str(ticket_id), update)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return ticket


@app.get("/stats", response_model=Stats, dependencies=[Depends(require_admin)])
def stats(store: Store = Depends(get_store)) -> Stats:
    return store.stats()
