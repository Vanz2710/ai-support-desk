"""Storage: Postgres + pgvector in production, an in-memory store for tests and local dev."""

from __future__ import annotations

import math
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from app.schemas import RetrievedChunk, Stats, Ticket, TicketUpdate


@dataclass
class ChunkRecord:
    collection: str
    doc_path: str
    title: str
    url: str
    heading: str | None
    content: str
    content_hash: str
    embedding: list[float] | None = None


@dataclass
class LogEntry:
    collection: str
    category: str
    outcome: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    retrieved_chunk_ids: list[int] = field(default_factory=list)
    top_similarity: float | None = None  # None when retrieval didn't run (out of scope)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class Store(Protocol):
    def search(self, collection: str, embedding: list[float], k: int) -> list[RetrievedChunk]: ...
    def existing_hashes(self, collection: str) -> set[str]: ...
    def upsert_chunks(self, chunks: list[ChunkRecord]) -> int: ...
    def delete_missing(self, collection: str, keep_hashes: set[str]) -> int: ...
    def create_ticket(self, ticket: Ticket) -> Ticket: ...
    def list_tickets(self, status: str | None = None) -> list[Ticket]: ...
    def update_ticket(self, ticket_id: str, update: TicketUpdate) -> Ticket | None: ...
    def log_request(self, entry: LogEntry) -> None: ...
    def stats(self) -> Stats: ...


def new_ticket_id() -> str:
    return str(uuid.uuid4())


def _build_stats(logs: list[LogEntry], open_tickets: int) -> Stats:
    outcomes = Counter(e.outcome for e in logs)
    answered, escalated = outcomes["answered"], outcomes["escalated"]
    resolvable = answered + escalated
    return Stats(
        total_requests=len(logs),
        answered=answered,
        escalated=escalated,
        out_of_scope=outcomes["out_of_scope"],
        auto_resolution_rate=round(answered / resolvable, 4) if resolvable else 0.0,
        open_tickets=open_tickets,
        by_category=dict(Counter(e.category for e in logs)),
        avg_latency_ms=round(sum(e.latency_ms for e in logs) / len(logs), 1) if logs else None,
    )


# ---------------- In-memory ----------------

class MemoryStore:
    def __init__(self) -> None:
        self.chunks: dict[int, ChunkRecord] = {}
        self.tickets: dict[str, Ticket] = {}
        self.logs: list[LogEntry] = []
        self._next_id = 1

    def search(self, collection: str, embedding: list[float], k: int) -> list[RetrievedChunk]:
        def cosine(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b, strict=True))
            na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
            return dot / (na * nb) if na and nb else 0.0

        scored = [
            (cosine(embedding, c.embedding), cid, c)
            for cid, c in self.chunks.items()
            if c.collection == collection and c.embedding is not None
        ]
        scored.sort(key=lambda t: t[0], reverse=True)
        return [
            RetrievedChunk(id=cid, collection=c.collection, title=c.title, url=c.url,
                           heading=c.heading, content=c.content, similarity=round(sim, 4))
            for sim, cid, c in scored[:k]
        ]

    def existing_hashes(self, collection: str) -> set[str]:
        return {c.content_hash for c in self.chunks.values() if c.collection == collection}

    def upsert_chunks(self, chunks: list[ChunkRecord]) -> int:
        existing = {(c.collection, c.content_hash) for c in self.chunks.values()}
        added = 0
        for c in chunks:
            if (c.collection, c.content_hash) in existing:
                continue
            self.chunks[self._next_id] = c
            self._next_id += 1
            added += 1
        return added

    def delete_missing(self, collection: str, keep_hashes: set[str]) -> int:
        doomed = [i for i, c in self.chunks.items() if c.collection == collection and c.content_hash not in keep_hashes]
        for i in doomed:
            del self.chunks[i]
        return len(doomed)

    def create_ticket(self, ticket: Ticket) -> Ticket:
        self.tickets[ticket.id] = ticket
        return ticket

    def list_tickets(self, status: str | None = None) -> list[Ticket]:
        items = [t for t in self.tickets.values() if status is None or t.status == status]
        return sorted(items, key=lambda t: t.created_at, reverse=True)

    def update_ticket(self, ticket_id: str, update: TicketUpdate) -> Ticket | None:
        t = self.tickets.get(ticket_id)
        if t is None:
            return None
        t = t.model_copy(update=update.model_dump(exclude_none=True))
        self.tickets[ticket_id] = t
        return t

    def log_request(self, entry: LogEntry) -> None:
        self.logs.append(entry)

    def stats(self) -> Stats:
        return _build_stats(self.logs, sum(1 for t in self.tickets.values() if t.status == "open"))


# ---------------- Postgres + pgvector ----------------

class PostgresStore:
    def __init__(self, database_url: str):
        from pgvector.psycopg import register_vector
        from psycopg_pool import ConnectionPool

        self.pool = ConnectionPool(
            database_url,
            min_size=1,
            max_size=5,
            configure=register_vector,
            # Supabase's transaction pooler does not support prepared statements.
            kwargs={"prepare_threshold": None},
            open=True,
        )

    def close(self) -> None:
        self.pool.close()

    def _vec(self, embedding: list[float]):
        import numpy as np

        return np.array(embedding, dtype=np.float32)

    def search(self, collection: str, embedding: list[float], k: int) -> list[RetrievedChunk]:
        sql = """
            select id, collection, title, url, heading, content, 1 - (embedding <=> %(q)s) as similarity
            from chunks where collection = %(c)s
            order by embedding <=> %(q)s
            limit %(k)s
        """
        with self.pool.connection() as conn:
            rows = conn.execute(sql, {"q": self._vec(embedding), "c": collection, "k": k}).fetchall()
        return [
            RetrievedChunk(id=r[0], collection=r[1], title=r[2], url=r[3], heading=r[4],
                           content=r[5], similarity=round(float(r[6]), 4))
            for r in rows
        ]

    def existing_hashes(self, collection: str) -> set[str]:
        with self.pool.connection() as conn:
            rows = conn.execute("select content_hash from chunks where collection = %s", (collection,)).fetchall()
        return {r[0] for r in rows}

    def upsert_chunks(self, chunks: list[ChunkRecord]) -> int:
        sql = """
            insert into chunks (collection, doc_path, title, url, heading, content, embedding, content_hash)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (collection, content_hash) do nothing
        """
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(sql, [
                (c.collection, c.doc_path, c.title, c.url, c.heading, c.content, self._vec(c.embedding), c.content_hash)
                for c in chunks
            ])
            return cur.rowcount

    def delete_missing(self, collection: str, keep_hashes: set[str]) -> int:
        with self.pool.connection() as conn:
            cur = conn.execute(
                "delete from chunks where collection = %s and not (content_hash = any(%s))",
                (collection, list(keep_hashes)),
            )
            return cur.rowcount

    _TICKET_COLS = ("id, created_at, status, category, urgency, question, summary, "
                    "draft_reply, user_email, retrieved_chunk_ids")

    def _ticket(self, r) -> Ticket:
        return Ticket(id=str(r[0]), created_at=r[1], status=r[2], category=r[3], urgency=r[4], question=r[5],
                      summary=r[6], draft_reply=r[7], user_email=r[8], retrieved_chunk_ids=list(r[9] or []))

    def create_ticket(self, ticket: Ticket) -> Ticket:
        sql = f"""
            insert into tickets ({self._TICKET_COLS})
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            returning {self._TICKET_COLS}
        """
        t = ticket
        with self.pool.connection() as conn:
            row = conn.execute(sql, (t.id, t.created_at, t.status, t.category, t.urgency, t.question, t.summary,
                                     t.draft_reply, t.user_email, t.retrieved_chunk_ids)).fetchone()
        return self._ticket(row)

    def list_tickets(self, status: str | None = None) -> list[Ticket]:
        sql = f"select {self._TICKET_COLS} from tickets"
        params: tuple = ()
        if status:
            sql += " where status = %s"
            params = (status,)
        sql += " order by created_at desc limit 500"
        with self.pool.connection() as conn:
            return [self._ticket(r) for r in conn.execute(sql, params).fetchall()]

    def update_ticket(self, ticket_id: str, update: TicketUpdate) -> Ticket | None:
        fields = update.model_dump(exclude_none=True)
        if not fields:
            with self.pool.connection() as conn:
                row = conn.execute(f"select {self._TICKET_COLS} from tickets where id = %s", (ticket_id,)).fetchone()
            return self._ticket(row) if row else None
        # Column names come from the TicketUpdate model, never from user input.
        assignments = ", ".join(f"{name} = %({name})s" for name in fields)
        sql = f"update tickets set {assignments} where id = %(id)s returning {self._TICKET_COLS}"
        with self.pool.connection() as conn:
            row = conn.execute(sql, {**fields, "id": ticket_id}).fetchone()
        return self._ticket(row) if row else None

    def log_request(self, entry: LogEntry) -> None:
        sql = """
            insert into request_log (created_at, collection, category, outcome, latency_ms, input_tokens,
                                     output_tokens, retrieved_chunk_ids, top_similarity)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """
        e = entry
        with self.pool.connection() as conn:
            conn.execute(sql, (e.created_at, e.collection, e.category, e.outcome, e.latency_ms,
                               e.input_tokens, e.output_tokens, e.retrieved_chunk_ids, e.top_similarity))

    def stats(self) -> Stats:
        with self.pool.connection() as conn:
            agg = conn.execute("""
                select count(*),
                       count(*) filter (where outcome = 'answered'),
                       count(*) filter (where outcome = 'escalated'),
                       count(*) filter (where outcome = 'out_of_scope'),
                       avg(latency_ms)
                from request_log
            """).fetchone()
            cats = conn.execute("select category, count(*) from request_log group by category").fetchall()
            open_tickets = conn.execute("select count(*) from tickets where status = 'open'").fetchone()[0]
        total, answered, escalated, oos, avg_latency = agg
        resolvable = answered + escalated
        return Stats(
            total_requests=total, answered=answered, escalated=escalated, out_of_scope=oos,
            auto_resolution_rate=round(answered / resolvable, 4) if resolvable else 0.0,
            open_tickets=open_tickets, by_category={c: n for c, n in cats},
            avg_latency_ms=round(float(avg_latency), 1) if avg_latency is not None else None,
        )


def make_store(database_url: str | None) -> Store:
    return PostgresStore(database_url) if database_url else MemoryStore()


__all__ = ["ChunkRecord", "LogEntry", "MemoryStore", "PostgresStore", "Store", "make_store", "new_ticket_id"]
