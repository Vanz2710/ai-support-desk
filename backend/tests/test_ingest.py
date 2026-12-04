from pathlib import Path

from app.db import MemoryStore
from app.llm.provider import FakeEmbedder
from ingest.chunk import MAX_TOKENS, Chunk, approx_tokens, chunk_document, split_blocks
from ingest.embed_and_store import ingest, record_commit
from ingest.load_markdown import Document, clean, doc_url, inline_includes, load_collection, split_anchor

BASE = "https://fastapi.tiangolo.com/"


def test_doc_url_mapping():
    assert doc_url("tutorial/path-params.md", BASE) == "https://fastapi.tiangolo.com/tutorial/path-params/"
    assert doc_url("index.md", BASE) == "https://fastapi.tiangolo.com/"
    assert doc_url("tutorial/index.md", BASE) == "https://fastapi.tiangolo.com/tutorial/"


def test_split_anchor():
    assert split_anchor("Path Parameters { #path-parameters }") == ("Path Parameters", "path-parameters")
    assert split_anchor("No anchor") == ("No anchor", None)


def test_clean_strips_front_matter():
    assert clean("---\ninclude_yaml:\n  a: b\n---\n\n# Title\n").strip() == "# Title"


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    docs = repo / "docs" / "en" / "docs" / "tutorial"
    docs.mkdir(parents=True)
    src = repo / "docs_src" / "path_params"
    src.mkdir(parents=True)
    (src / "tutorial001.py").write_text("line1\nline2\nline3\n", encoding="utf-8")
    (docs / "path-params.md").write_text(
        "# Path Parameters { #path-parameters }\n\nIntro.\n\n"
        "{* ../../docs_src/path_params/tutorial001.py hl[2] *}\n\n"
        "## Typed { #typed }\n\n" + "Typed parameters are validated. " * 20 + "\n\n"
        "{* ../../docs_src/path_params/tutorial001.py ln[2:3] *}\n\n## Tiny { #tiny }\n\nShort.\n",
        encoding="utf-8",
    )
    (repo / "docs" / "en" / "docs" / "release-notes.md").write_text("# Release notes\n", encoding="utf-8")
    return repo


def test_inline_includes_and_line_selection(tmp_path):
    repo = _make_repo(tmp_path)
    text = inline_includes("{* ../../docs_src/path_params/tutorial001.py ln[2:3] *}", repo / "docs" / "en")
    assert text == "```python\nline2\nline3\n```"
    # Missing include files are dropped rather than left as raw directives.
    assert inline_includes("{* ../../docs_src/nope.py *}", repo / "docs" / "en") == ""


def test_load_collection_with_exclude(tmp_path):
    repo = _make_repo(tmp_path)
    docs = load_collection(repo, docs_glob="docs/en/docs/**/*.md", docs_root="docs/en/docs",
                           base_url=BASE, exclude=["docs/en/docs/release-notes.md"])
    assert [d.title for d in docs] == ["Path Parameters"]
    assert docs[0].url == "https://fastapi.tiangolo.com/tutorial/path-params/"
    assert "line1\nline2\nline3" in docs[0].text


def test_chunks_keep_headings_and_anchors(tmp_path):
    repo = _make_repo(tmp_path)
    [doc] = load_collection(repo, docs_glob="docs/en/docs/tutorial/*.md", docs_root="docs/en/docs", base_url=BASE)
    chunks = chunk_document(doc)
    typed = [c for c in chunks if c.heading == "Typed"]
    assert typed and typed[0].cite_url.endswith("/tutorial/path-params/#typed")
    assert "{ #" not in "".join(c.content for c in chunks)
    # A tiny section is merged into the previous chunk of the same page instead of standing alone.
    assert not [c for c in chunks if c.heading == "Tiny"]
    assert "## Tiny\n\nShort." in typed[0].content


def test_code_blocks_never_split():
    code = "```python\n" + "\n".join(f"x{i} = {i}" for i in range(2000)) + "\n```"
    prose = "\n\n".join(f"Paragraph {i} " + "word " * 80 for i in range(30))
    doc = Document(doc_path="d.md", title="T", url=BASE, text=f"# T\n\n## Big\n\n{prose}\n\n{code}\n\n{prose}\n")
    chunks = chunk_document(doc)
    holding = [c for c in chunks if "x0 = 0" in c.content]
    assert len(holding) == 1 and "x1999 = 1999" in holding[0].content
    for c in chunks:
        assert c.content.count("```") % 2 == 0
        if "```" not in c.content:
            assert approx_tokens(c.content) <= MAX_TOKENS + 50  # + repeated heading
    assert len(chunks) > 3
    assert all(c.heading == "Big" for c in chunks[1:])


def test_fence_lines_are_not_headings():
    blocks = split_blocks(["```bash", "# not a heading", "```", "", "text"])
    assert blocks == ["```bash\n# not a heading\n```", "text"]


def test_record_commit_keeps_comments(tmp_path):
    f = tmp_path / "collections.yaml"
    f.write_text("# comment\nfastapi:\n  product: FastAPI\n  ingested_commit: null\nother:\n  ingested_commit: null\n",
                 encoding="utf-8")
    record_commit("fastapi", "abc123", f)
    text = f.read_text(encoding="utf-8")
    assert "# comment" in text
    assert "fastapi:\n  product: FastAPI\n  ingested_commit: abc123" in text
    assert "other:\n  ingested_commit: null" in text


def test_intro_chunk_stores_page_title_as_heading_without_changing_its_hash():
    intro = Chunk(doc_path="tutorial/cors.md", title="CORS", url=BASE + "tutorial/cors/", heading=None,
                  anchor=None, content="Intro text.")
    hash_before = intro.content_hash
    store = MemoryStore()
    assert ingest("fastapi", [intro], store=store, embedder=FakeEmbedder(64))["added"] == 1
    [stored] = store.chunks.values()
    assert stored.heading == "CORS" and stored.content_hash == hash_before
    # Re-ingesting finds the same hash: nothing is re-embedded.
    assert ingest("fastapi", [intro], store=store, embedder=FakeEmbedder(64))["added"] == 0
