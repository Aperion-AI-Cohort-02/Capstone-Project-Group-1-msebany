"""The one Gemini client every part of PriorAuth Intelligence uses.

- Key and model names come from priorauth.config.Settings: GEMINI_API_KEY, then
  GOOGLE_API_KEY, from the environment, else from .env (read with dotenv_values, never
  loaded, so .env's other settings stay out of os.environ). PRIORAUTH_OFFLINE=1 hides any
  key (tests/conftest.py sets it for every test).
- Settings are read fresh on every lookup, not cached: a key added to .env or the
  environment is seen at once, and an offline switch set later can never be bypassed by
  a copy cached while a key was visible.
- generate_json: a schema-checked JSON answer (temperature 0) or None. It never raises: a
  network error, quota error (429), bad key, or invalid answer is logged, and the caller
  falls back to its rule-based path.
- embed: vectors for a list of texts, or None on failure.
- Every call returns a Usage, so callers can add tokens to the run's guards and reports.

Tests pass a fake client (tests/fakes.py::FakeGemini); nothing here is called without one
unless a key exists.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

from pydantic import BaseModel

from priorauth.config import (  # noqa: F401  re-exported: callers and tests use gemini.X
    DEFAULT_EMBED_MODEL,
    DEFAULT_MODEL,
    EMBED_MODEL_ENV,
    KEY_NAMES,
    MODEL_ENV,
    OFFLINE_ENV,
    Settings,
)

log = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 4000

_warned: set[str] = set()


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, other: Usage) -> Usage:
        """Add other's counts to this one (in place) and return self."""
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.calls += other.calls
        return self

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


def _settings() -> Settings:
    """Read now (see the module docstring for why this is not get_settings())."""
    return Settings()


def api_key() -> str | None:
    s = _settings()
    if s.offline or s.gemini_api_key is None:
        return None
    return s.gemini_api_key.get_secret_value()


def _sdk_installed() -> bool:
    try:
        from google import genai  # noqa: F401
    except ImportError:
        return False
    return True


def available() -> bool:
    """True when a key exists and the google-genai SDK (agents extra) is installed."""
    return api_key() is not None and _sdk_installed()


@lru_cache(maxsize=1)
def get_client():
    from google import genai

    return genai.Client(api_key=api_key())


def warn_no_key(part: str) -> None:
    """Log once per part per process that it is running its rule-based version."""
    if part not in _warned:
        _warned.add(part)
        log.warning("No Gemini key (GEMINI_API_KEY): %s uses its rule-based version.", part)


def _model(model: str | None, *, embedding: bool = False) -> str:
    """An explicit model wins, then Settings (environment, .env, default)."""
    if model:
        return model
    s = _settings()
    return s.gemini_embed_model if embedding else s.gemini_model


def embed_model() -> str:
    """The model embed() uses when none is passed (e.g. to key a cache of its vectors)."""
    return _model(None, embedding=True)


def _usage_of(response) -> Usage:
    meta = getattr(response, "usage_metadata", None)
    return Usage(
        input_tokens=getattr(meta, "prompt_token_count", 0) or 0,
        output_tokens=getattr(meta, "candidates_token_count", 0) or 0,
        calls=1,
    )


def generate_json[T: BaseModel](
    prompt: str, schema: type[T], system: str, *, client=None, model: str | None = None
) -> tuple[T | None, Usage]:
    """Ask for a JSON answer matching schema. (answer, usage); answer is None on any failure."""
    usage = Usage(calls=1)
    try:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            temperature=0,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        response = (client or get_client()).models.generate_content(
            model=_model(model), contents=prompt, config=config
        )
        usage = _usage_of(response)
        return schema.model_validate_json(response.text or ""), usage
    # Broad on purpose: callers must keep running on their rule path whatever goes wrong
    # here (network, quota, bad key, blocked or invalid answer); the reason is logged.
    except Exception as e:  # noqa: BLE001
        log.warning("Gemini %s request failed: %s", schema.__name__, e)
        return None, usage


def embed(
    texts: list[str], *, client=None, model: str | None = None
) -> tuple[list[list[float]] | None, Usage]:
    """Embedding vectors for texts, in order. (vectors, usage); vectors is None on failure."""
    if not texts:
        return [], Usage()
    usage = Usage(calls=1)
    try:
        response = (client or get_client()).models.embed_content(
            model=_model(model, embedding=True), contents=list(texts)
        )
        meta = getattr(response, "usage_metadata", None)
        usage.input_tokens = getattr(meta, "prompt_token_count", 0) or 0
        vectors = [list(e.values) for e in response.embeddings]
        if len(vectors) != len(texts):
            raise ValueError(f"{len(vectors)} vectors for {len(texts)} texts")
        return vectors, usage
    except Exception as e:  # noqa: BLE001  same reason as generate_json
        log.warning("Gemini embedding request failed: %s", e)
        return None, usage
