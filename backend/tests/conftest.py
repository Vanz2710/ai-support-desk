import os

# Tests never call real providers or databases.
os.environ.update({
    "LLM_PROVIDER": "fake",
    "EMBEDDING_PROVIDER": "fake",
    "DATABASE_URL": "",
    "ADMIN_TOKEN": "test-admin-token",
})

import pytest  # noqa: E402

from app.db import ChunkRecord, MemoryStore  # noqa: E402
from app.llm.provider import FakeEmbedder, FakeLLM  # noqa: E402
from app.pipeline import Deps  # noqa: E402

DOCS = [
    ("Path Parameters", "https://fastapi.tiangolo.com/tutorial/path-params/", None,
     "You can declare path parameters with Python format string syntax: @app.get('/items/{item_id}') "
     "and a function argument item_id."),
    ("Handling Errors", "https://fastapi.tiangolo.com/tutorial/handling-errors/#use-httpexception", "Use HTTPException",
     "To return HTTP responses with errors to the client you use HTTPException. raise HTTPException(status_code=404)."),
    ("CORS", "https://fastapi.tiangolo.com/tutorial/cors/", None,
     "Use CORSMiddleware to allow cross origin requests from a frontend such as React."),
]


@pytest.fixture
def embedder():
    return FakeEmbedder(dim=256)


@pytest.fixture
def store(embedder):
    s = MemoryStore()
    texts = [f"{t}\n{c}" for t, _, _, c in DOCS]
    vectors = embedder.embed(texts, kind="document")
    s.upsert_chunks([
        ChunkRecord(collection="fastapi", doc_path=f"d{i}.md", title=t, url=u, heading=h, content=c,
                    content_hash=f"h{i}", embedding=v)
        for i, ((t, u, h, c), v) in enumerate(zip(DOCS, vectors, strict=True))
    ])
    return s


@pytest.fixture
def make_deps(store, embedder):
    def _make(responses, threshold=0.2):
        return Deps(llm=FakeLLM(responses), embedder=embedder, store=store, top_k=6, threshold=threshold)
    return _make
