"""LLM and embedding providers behind one small interface, selected by env vars.

Swap providers by implementing `LLM` / `Embedder` and registering them in `get_llm` / `get_embedder`.
"""

from __future__ import annotations

import hashlib
import math
import time
from typing import Protocol, TypeVar

from pydantic import BaseModel

from app.config import Settings

T = TypeVar("T", bound=BaseModel)


class ProviderUnavailable(Exception):
    """Timeout, rate limit or server error after retries. The API turns this into HTTP 503."""


class StructuredOutputError(Exception):
    """The model did not return output matching the schema (or refused)."""


class LLMResult(BaseModel):
    parsed: BaseModel
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(Protocol):
    def structured(self, *, system: str, user: str, schema: type[T], effort: str = "medium") -> LLMResult: ...


class Embedder(Protocol):
    def embed(self, texts: list[str], *, kind: str) -> list[list[float]]: ...


# ---------------- Anthropic ----------------

class AnthropicLLM:
    def __init__(self, settings: Settings):
        import anthropic

        self._anthropic = anthropic
        # The SDK retries 408/409/429/5xx and connection errors with exponential backoff.
        self.client = anthropic.Anthropic(
            api_key=settings.anthropic_api_key or None,
            timeout=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
        )
        self.model = settings.resolved_llm_model

    def structured(self, *, system: str, user: str, schema: type[T], effort: str = "medium") -> LLMResult:
        a = self._anthropic
        try:
            response = self.client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
                output_config={"effort": effort},
                # On a safety decline, re-run on a fallback model chosen by the API.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except (a.RateLimitError, a.APITimeoutError, a.APIConnectionError, a.InternalServerError) as exc:
            raise ProviderUnavailable(str(exc)) from exc
        except a.APIStatusError as exc:
            if exc.status_code >= 500:
                raise ProviderUnavailable(str(exc)) from exc
            raise

        if response.stop_reason in ("refusal", "max_tokens") or response.parsed_output is None:
            raise StructuredOutputError(f"stop_reason={response.stop_reason}")
        return LLMResult(
            parsed=response.parsed_output,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )


# ---------------- Google Gemini (free tier) ----------------

# Retry server errors with exponential backoff before giving up with a 503.
_SERVER_ERRORS = [500, 502, 503, 504]


def _gemini_client(settings: Settings, *, retry_rate_limits: bool = True):
    """retry_rate_limits=False for embeddings: free-tier quotas count every attempt, including rejected
    ones, so quick SDK retries of a 429 burn the per-minute quota and it never recovers. Callers that
    batch (ingest) wait for the window to reset instead."""
    from google import genai
    from google.genai import types

    statuses = ([429] if retry_rate_limits else []) + _SERVER_ERRORS
    return genai.Client(
        api_key=settings.gemini_api_key or None,
        http_options=types.HttpOptions(
            timeout=int(settings.llm_timeout_s * 1000),  # milliseconds
            retry_options=types.HttpRetryOptions(
                attempts=settings.llm_max_retries + 1, initial_delay=2.0, max_delay=30.0,
                http_status_codes=statuses,
            ),
        ),
    )


def _gemini_unavailable(exc: Exception) -> bool:
    from google.genai import errors

    if isinstance(exc, errors.ServerError):
        return True
    if isinstance(exc, errors.ClientError):
        return getattr(exc, "code", None) == 429
    # Network failures / timeouts surface as httpx errors.
    return type(exc).__module__.startswith(("httpx", "httpcore"))


class GeminiLLM:
    def __init__(self, settings: Settings):
        self.client = _gemini_client(settings)
        self.model = settings.resolved_llm_model

    def structured(self, *, system: str, user: str, schema: type[T], effort: str = "medium") -> LLMResult:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
        )
        try:
            response = self.client.models.generate_content(model=self.model, contents=user, config=config)
        except Exception as exc:
            if _gemini_unavailable(exc):
                raise ProviderUnavailable(str(exc)) from exc
            raise

        text = response.text or ""
        try:
            parsed = schema.model_validate_json(text)
        except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
            reason = response.candidates[0].finish_reason if response.candidates else "no candidates"
            raise StructuredOutputError(f"finish_reason={reason}: {exc}") from exc
        usage = response.usage_metadata
        return LLMResult(
            parsed=parsed,
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)) if usage else 0,
        )


class GeminiEmbedder:
    """gemini-embedding-2 has no task_type; queries and documents use the documented prompt prefixes."""

    BATCH = 100

    def __init__(self, settings: Settings):
        self.client = _gemini_client(settings, retry_rate_limits=False)
        self.model = settings.resolved_embedding_model
        self.dim = settings.embedding_dim

    @staticmethod
    def format(text: str, kind: str) -> str:
        if kind == "query":
            return f"task: search result | query: {text}"
        return f"title: none | text: {text}"

    def embed(self, texts: list[str], *, kind: str) -> list[list[float]]:
        from google.genai import types

        out: list[list[float]] = []
        config = types.EmbedContentConfig(output_dimensionality=self.dim)
        for i in range(0, len(texts), self.BATCH):
            # Each text must be its own Content: gemini-embedding-2 is multimodal and merges a plain
            # list of strings into ONE embedding.
            batch = [types.Content(parts=[types.Part(text=self.format(t, kind))])
                     for t in texts[i : i + self.BATCH]]
            try:
                res = self.client.models.embed_content(model=self.model, contents=batch, config=config)
            except Exception as exc:
                if _gemini_unavailable(exc):
                    raise ProviderUnavailable(str(exc)) from exc
                raise
            if len(res.embeddings) != len(batch):
                raise RuntimeError(f"Expected {len(batch)} embeddings, got {len(res.embeddings)}")
            out.extend(_normalize(e.values) for e in res.embeddings)
        return out


def _normalize(v: list[float]) -> list[float]:
    """Unit length, so cosine distance is meaningful even if the model doesn't normalize truncated vectors."""
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


# ---------------- Voyage embeddings ----------------

class VoyageEmbedder:
    BATCH = 128

    def __init__(self, settings: Settings):
        import voyageai

        self._voyageai = voyageai
        self.client = voyageai.Client(api_key=settings.voyage_api_key or None, max_retries=settings.llm_max_retries)
        self.model = settings.resolved_embedding_model
        self.dim = settings.embedding_dim

    def embed(self, texts: list[str], *, kind: str) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), self.BATCH):
            batch = texts[i : i + self.BATCH]
            try:
                res = self.client.embed(batch, model=self.model, input_type=kind, output_dimension=self.dim)
            except (
                self._voyageai.error.RateLimitError,
                self._voyageai.error.APIConnectionError,
                self._voyageai.error.ServerError,
                self._voyageai.error.ServiceUnavailableError,
            ) as exc:
                raise ProviderUnavailable(str(exc)) from exc
            out.extend(res.embeddings)
        return out


# ---------------- Fakes for offline tests ----------------

class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder: similar texts get similar vectors."""

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts: list[str], *, kind: str) -> list[list[float]]:
        vectors = []
        for text in texts:
            v = [0.0] * self.dim
            for word in text.lower().split():
                word = word.strip(".,:;!?()[]{}\"'`")
                if len(word) < 3:
                    continue
                h = int(hashlib.md5(word.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            vectors.append([x / norm for x in v])
        return vectors


class FakeLLM:
    """Returns queued responses per schema; used by unit tests."""

    def __init__(self, responses: dict[type[BaseModel], list[BaseModel | Exception]] | None = None):
        self.responses = responses or {}
        self.calls: list[tuple[type[BaseModel], str, str]] = []

    def structured(self, *, system: str, user: str, schema: type[T], effort: str = "medium") -> LLMResult:
        self.calls.append((schema, system, user))
        queue = self.responses.get(schema)
        if not queue:
            raise AssertionError(f"FakeLLM has no response queued for {schema.__name__}")
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResult(parsed=item, input_tokens=10, output_tokens=5)


def get_llm(settings: Settings) -> LLM:
    if settings.llm_provider == "gemini":
        return GeminiLLM(settings)
    if settings.llm_provider == "anthropic":
        return AnthropicLLM(settings)
    if settings.llm_provider == "fake":
        return FakeLLM()
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")


def get_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "gemini":
        return GeminiEmbedder(settings)
    if settings.embedding_provider == "voyage":
        return VoyageEmbedder(settings)
    if settings.embedding_provider == "fake":
        return FakeEmbedder(settings.embedding_dim)
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider}")


def now_ms() -> int:
    return int(time.perf_counter() * 1000)
