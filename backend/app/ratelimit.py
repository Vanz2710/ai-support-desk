"""In-memory rate limits for /ask.

Each question costs one embedding request and 2-3 LLM calls on Gemini's free tier, so a public demo needs:
- per-client limits (per minute and per rolling 24 h), so one person can't hog the service, and
- a global rolling-24 h cap, so many clients together can't exhaust the daily quota.

In-memory is enough for one Render free instance. Counters reset when the instance restarts (after 15 min
idle). Several instances would need a shared store such as Redis.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass

from fastapi import Request

MINUTE = 60.0
DAY = 86_400.0


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_s: int = 0
    reason: str = ""


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int, global_per_day: int, clock=time.monotonic):
        # 0 disables a limit.
        self.per_minute = per_minute
        self.per_day = per_day
        self.global_per_day = global_per_day
        self._clock = clock
        self._lock = threading.Lock()  # sync endpoints run in a threadpool
        self._clients: dict[str, deque[float]] = {}
        self._global: deque[float] = deque()

    def check(self, key: str) -> Decision:
        """Count one request for `key` if it is within every limit. Rejected requests are not counted."""
        now = self._clock()
        with self._lock:
            hits = self._clients.setdefault(key, deque())
            _prune(hits, now - DAY)
            _prune(self._global, now - DAY)

            if self.per_minute:
                recent = [t for t in hits if t > now - MINUTE]
                if len(recent) >= self.per_minute:
                    return Decision(False, _retry(recent[0] + MINUTE - now), "minute")
            if self.per_day and len(hits) >= self.per_day:
                return Decision(False, _retry(hits[0] + DAY - now), "day")
            if self.global_per_day and len(self._global) >= self.global_per_day:
                return Decision(False, _retry(self._global[0] + DAY - now), "global")

            hits.append(now)
            self._global.append(now)
            if len(self._clients) > 10_000:  # forget idle clients so memory stays bounded
                self._clients = {k: v for k, v in self._clients.items() if v and v[-1] > now - DAY}
            return Decision(True)


def _prune(hits: deque[float], cutoff: float) -> None:
    while hits and hits[0] <= cutoff:
        hits.popleft()


def _retry(seconds: float) -> int:
    return max(1, int(seconds + 0.999))


def client_key(request: Request, admin_token: str | None) -> str:
    """Who is asking.

    The Vercel proxy calls the backend server-side, so every chat request arrives from Vercel's IP. The proxy
    forwards the visitor's IP in X-Client-IP, and that header is trusted only together with the shared admin
    token, so a direct caller can't pick its own key. Direct callers are keyed by the last X-Forwarded-For hop
    (added by Render's proxy, not by the client).
    """
    forwarded_ip = request.headers.get("x-client-ip", "").strip()
    token = request.headers.get("x-admin-token")
    if forwarded_ip and admin_token and token and secrets.compare_digest(token, admin_token):
        return "ip:" + forwarded_ip[:64]
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return "ip:" + xff.split(",")[-1].strip()[:64]
    return "ip:" + (request.client.host if request.client else "unknown")
