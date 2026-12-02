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
        self.model = settings.llm_model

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


# ---------------- Voyage embeddings ----------------

class VoyageEmbedder:
    BATCH = 128

    def __init__(self, settings: Settings):
        import voyageai

        self._voyageai = voyageai
        self.client = voyageai.Client(api_key=settings.voyage_api_key or None, max_retries=settings.llm_max_retries)
        self.model = settings.embedding_model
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
    if settings.llm_provider == "anthropic":
        return AnthropicLLM(settings)
    if settings.llm_provider == "fake":
        return FakeLLM()
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")


def get_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "voyage":
        return VoyageEmbedder(settings)
    if settings.embedding_provider == "fake":
        return FakeEmbedder(settings.embedding_dim)
    raise ValueError(f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider}")


def now_ms() -> int:
    return int(time.perf_counter() * 1000)
