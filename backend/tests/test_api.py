import pytest
from fastapi.testclient import TestClient

from app.llm.provider import ProviderUnavailable
from app.main import app, get_deps, get_limiter, get_store
from app.ratelimit import RateLimiter
from app.schemas import TicketDraft, TriageResult

ADMIN = {"X-Admin-Token": "test-admin-token"}


@pytest.fixture
def client(make_deps, store):
    def use(responses, limiter=None):
        deps = make_deps(responses)
        limiter = limiter or RateLimiter(0, 0, 0)  # unlimited unless a test passes one
        app.dependency_overrides[get_deps] = lambda: deps
        app.dependency_overrides[get_store] = lambda: store
        app.dependency_overrides[get_limiter] = lambda: limiter
        return TestClient(app)
    yield use
    app.dependency_overrides.clear()


@pytest.mark.parametrize("email", ["string", "no-at-sign.com", "a@b", "two words@x.com"])
def test_ask_rejects_malformed_email(client, email):
    c = client({})
    r = c.post("/ask", json={"question": "How do I add CORS?", "collection": "fastapi", "email": email})
    assert r.status_code == 422


def test_health():
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_ask_contract_and_ticket_flow(client):
    c = client({TriageResult: [TriageResult(in_scope=True, category="bug_report", urgency="high")],
                TicketDraft: [TicketDraft(summary="Upload crash", draft_reply="We'll follow up.")]})
    r = c.post("/ask", json={"question": "500 on uploads", "collection": "fastapi", "email": None})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"outcome", "answer", "citations", "triage", "ticket_id", "latency_ms"}
    assert body["outcome"] == "escalated" and body["triage"] == {"category": "bug_report", "urgency": "high"}

    tickets = c.get("/tickets", headers=ADMIN).json()
    assert [t["id"] for t in tickets] == [body["ticket_id"]]

    patched = c.patch(f"/tickets/{body['ticket_id']}", json={"status": "resolved"}, headers=ADMIN)
    assert patched.status_code == 200 and patched.json()["status"] == "resolved"

    stats = c.get("/stats", headers=ADMIN).json()
    assert stats["escalated"] == 1 and stats["auto_resolution_rate"] == 0.0 and stats["open_tickets"] == 0


def test_dashboard_endpoints_require_admin_token(client):
    c = client({})
    assert c.get("/tickets").status_code == 401
    assert c.get("/stats", headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert c.patch("/tickets/00000000-0000-0000-0000-000000000000", json={}).status_code == 401


def test_patch_unknown_or_malformed_ticket(client):
    c = client({})
    assert c.patch("/tickets/00000000-0000-0000-0000-000000000000", json={}, headers=ADMIN).status_code == 404
    assert c.patch("/tickets/not-a-uuid", json={}, headers=ADMIN).status_code == 422


def test_unknown_collection_404(client):
    c = client({})
    assert c.post("/ask", json={"question": "hi", "collection": "nope"}).status_code == 404


def test_provider_outage_returns_friendly_503(client):
    c = client({TriageResult: [ProviderUnavailable("rate limited")]})
    r = c.post("/ask", json={"question": "How do I add CORS?"})
    assert r.status_code == 503
    assert "try again" in r.json()["detail"]


def test_empty_question_rejected(client):
    assert client({}).post("/ask", json={"question": ""}).status_code == 422


def test_ask_rate_limited_with_friendly_429(client):
    out_of_scope = TriageResult(in_scope=False, category="other", urgency="low")
    c = client({TriageResult: [out_of_scope, out_of_scope]}, limiter=RateLimiter(1, 0, 0))
    body = {"question": "nasi lemak recipe", "collection": "fastapi"}
    assert c.post("/ask", json=body).status_code == 200
    r = c.post("/ask", json=body)
    assert r.status_code == 429
    assert "wait a moment" in r.json()["detail"]
    assert int(r.headers["Retry-After"]) >= 1


def test_forwarded_client_ip_trusted_only_with_token(client):
    out_of_scope = TriageResult(in_scope=False, category="other", urgency="low")
    c = client({TriageResult: [out_of_scope] * 3}, limiter=RateLimiter(1, 0, 0))
    body = {"question": "nasi lemak recipe", "collection": "fastapi"}
    proxied = {**ADMIN, "X-Client-IP": "203.0.113.7"}
    assert c.post("/ask", json=body, headers=proxied).status_code == 200
    # A different visitor behind the same proxy gets their own bucket.
    assert c.post("/ask", json=body, headers={**ADMIN, "X-Client-IP": "203.0.113.8"}).status_code == 200
    # Without the token, X-Client-IP is ignored: this lands in the direct caller's bucket.
    assert c.post("/ask", json=body, headers={"X-Client-IP": "198.51.100.1"}).status_code == 200
    assert c.post("/ask", json=body, headers={"X-Client-IP": "198.51.100.2"}).status_code == 429
