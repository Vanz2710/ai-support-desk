from app.pipeline import answer_question
from app.retrieval import _interleave, retrieve
from app.schemas import AskRequest, GeneratedAnswer, RetrievedChunk, TriageResult

QUERIES = ["return HTTP responses with errors to the client", "CORSMiddleware React frontend"]


def chunk(i: int, sim: float) -> RetrievedChunk:
    return RetrievedChunk(id=i, collection="fastapi", title=f"t{i}", url=f"u{i}", heading=None,
                          content="c", similarity=sim)


def test_interleave_round_robins_and_dedupes():
    a = [chunk(1, 0.9), chunk(2, 0.8), chunk(3, 0.7)]
    b = [chunk(10, 0.6), chunk(2, 0.5), chunk(11, 0.4)]
    assert [c.id for c in _interleave([a, b], 4)] == [1, 10, 2, 3]
    assert [c.id for c in _interleave([a, b], 10)] == [1, 10, 2, 3, 11]
    assert _interleave([], 6) == []


def test_each_sub_query_gets_its_own_best_chunk(store, embedder):
    found = retrieve(QUERIES, "fastapi",
                     store=store, embedder=embedder, top_k=2, threshold=0.2)
    assert {h.title for h in found.chunks} == {"Handling Errors", "CORS"}
    assert found.top_similarity == max(h.similarity for h in found.chunks)


def test_top_similarity_is_kept_when_nothing_passes_the_threshold(store, embedder):
    found = retrieve(["CORSMiddleware React frontend"], "fastapi",
                     store=store, embedder=embedder, top_k=6, threshold=0.999)
    assert found.chunks == []
    assert found.top_similarity is not None and 0 < found.top_similarity < 0.999


def test_pipeline_uses_triage_search_queries(make_deps, store):
    cors_id = next(i for i, c in store.chunks.items() if c.title == "CORS")
    errors_id = next(i for i, c in store.chunks.items() if c.title == "Handling Errors")
    deps = make_deps({
        TriageResult: [TriageResult(in_scope=True, category="how_to", urgency="normal",
                                    search_queries=QUERIES)],
        GeneratedAnswer: [GeneratedAnswer(answerable=True, answer="Use HTTPException and CORSMiddleware.",
                                          cited_chunk_ids=[errors_id, cors_id])],
    })
    deps.top_k = 2
    res = answer_question(AskRequest(question="How do I return a 404, and allow my React app to call the API?"),
                          "FastAPI", deps)
    assert res.response.outcome == "answered"
    assert {c.id for c in res.chunks} == {errors_id, cors_id}
    assert len(res.response.citations) == 2
