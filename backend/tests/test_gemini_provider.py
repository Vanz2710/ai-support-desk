"""Gemini provider with a stubbed client: no network, no key needed."""

import math
from types import SimpleNamespace

import pytest
from google.genai import errors, types

from app.config import Settings
from app.llm.provider import (
    GeminiEmbedder,
    GeminiLLM,
    ProviderUnavailable,
    StructuredOutputError,
    get_embedder,
    get_llm,
)
from app.schemas import TriageResult


class StubModels:
    def __init__(self, *, text=None, exc=None, dims=4):
        self.text, self.exc, self.dims = text, exc, dims
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append(("generate", model, contents, config))
        if self.exc:
            raise self.exc
        usage = SimpleNamespace(prompt_token_count=100, candidates_token_count=20, thoughts_token_count=30)
        return SimpleNamespace(text=self.text, usage_metadata=usage,
                               candidates=[SimpleNamespace(finish_reason="STOP")])

    def embed_content(self, *, model, contents, config):
        self.calls.append(("embed", model, contents, config))
        if self.exc:
            raise self.exc
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[3.0, 4.0] + [0.0] * (self.dims - 2))
                                           for _ in contents])


def make(cls, **stub):
    obj = cls(Settings(gemini_api_key="test", embedding_dim=4))
    obj.client = SimpleNamespace(models=StubModels(**stub))
    return obj


def test_defaults_select_gemini():
    s = Settings(_env_file=None, llm_provider="gemini", embedding_provider="gemini", gemini_api_key="test")
    assert s.resolved_llm_model.startswith("gemini-")
    assert s.resolved_embedding_model.startswith("gemini-embedding")
    assert isinstance(get_llm(s), GeminiLLM) and isinstance(get_embedder(s), GeminiEmbedder)


def test_structured_output_parsed_and_tokens_counted():
    llm = make(GeminiLLM, text='{"in_scope": true, "category": "how_to", "urgency": "low"}')
    r = llm.structured(system="sys", user="<question>q</question>", schema=TriageResult)
    assert r.parsed == TriageResult(in_scope=True, category="how_to", urgency="low")
    assert (r.input_tokens, r.output_tokens) == (100, 50)  # output includes thinking tokens
    _, _, contents, config = llm.client.models.calls[0]
    assert contents == "<question>q</question>"
    assert config.system_instruction == "sys"
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["properties"]["category"]["enum"][0] == "how_to"


@pytest.mark.parametrize("text", ["not json", '{"in_scope": true, "category": "nope", "urgency": "low"}', None])
def test_invalid_output_is_structured_output_error(text):
    llm = make(GeminiLLM, text=text)
    with pytest.raises(StructuredOutputError):
        llm.structured(system="s", user="u", schema=TriageResult)


@pytest.mark.parametrize("exc", [
    errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}),
    errors.ServerError(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}}),
])
def test_rate_limit_and_server_errors_are_unavailable(exc):
    with pytest.raises(ProviderUnavailable):
        make(GeminiLLM, exc=exc).structured(system="s", user="u", schema=TriageResult)
    with pytest.raises(ProviderUnavailable):
        make(GeminiEmbedder, exc=exc).embed(["x"], kind="query")


def test_bad_key_is_not_reported_as_busy():
    bad_key = errors.ClientError(400, {"error": {"code": 400, "message": "API key not valid", "status": "INVALID"}})
    with pytest.raises(errors.ClientError):
        make(GeminiLLM, exc=bad_key).structured(system="s", user="u", schema=TriageResult)


def test_embedder_prefixes_batches_and_normalizes():
    emb = make(GeminiEmbedder)
    vectors = emb.embed([f"text {i}" for i in range(250)], kind="document")
    calls = emb.client.models.calls
    assert [len(c[2]) for c in calls] == [100, 100, 50]
    # One Content per text (a plain list of strings would be merged into one embedding).
    first = calls[0][2][0]
    assert isinstance(first, types.Content) and first.parts[0].text == "title: none | text: text 0"
    assert calls[0][3].output_dimensionality == 4
    assert len(vectors) == 250 and math.isclose(sum(x * x for x in vectors[0]), 1.0)
    assert vectors[0][:2] == [0.6, 0.8]

    emb.embed(["how do I add CORS?"], kind="query")
    assert calls[-1][2][0].parts[0].text == "task: search result | query: how do I add CORS?"


def test_embedder_rejects_count_mismatch():
    emb = make(GeminiEmbedder)
    emb.client.models.embed_content = lambda **kw: SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0])])
    with pytest.raises(RuntimeError, match="Expected 3 embeddings, got 1"):
        emb.embed(["a", "b", "c"], kind="document")
