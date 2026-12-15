"""The one Gemini client every part of PriorAuth Intelligence uses.

- Key: GEMINI_API_KEY, then GOOGLE_API_KEY, from the environment; otherwise read from .env
  with dotenv_values (never load_dotenv, so .env's other settings stay out of os.environ).
  PRIORAUTH_OFFLINE=1 hides any key (tests/conftest.py sets it for every test).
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
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

log = logging.getLogger(__name__)

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
MODEL_ENV = "PRIORAUTH_GEMINI_MODEL"
EMBED_MODEL_ENV = "PRIORAUTH_GEMINI_EMBED_MODEL"
KEY_NAMES = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
OFFLINE_ENV = "PRIORAUTH_OFFLINE"  # set (the test suite does) to act as if no key exists
MAX_OUTPUT_TOKENS = 4000

T = TypeVar("T", bound=BaseModel)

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


def api_key() -> str | None:
    if os.environ.get(OFFLINE_ENV):
        return None
    for name in KEY_NAMES:
        if os.environ.get(name):
            return os.environ[name].strip()
    from dotenv import dotenv_values

    dotenv = dotenv_values(Path.cwd() / ".env")  # read, never loaded into the environment
    for name in KEY_NAMES:
        if dotenv.get(name):
            return dotenv[name].strip()
    return None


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


def _model(model: str | None, env: str, default: str) -> str:
    return model or os.environ.get(env) or default


def _usage_of(response) -> Usage:
    meta = getattr(response, "usage_metadata", None)
    return Usage(input_tokens=getattr(meta, "prompt_token_count", 0) or 0,
                 output_tokens=getattr(meta, "candidates_token_count", 0) or 0,
                 calls=1)


def generate_json(prompt: str, schema: type[T], system: str, *, client=None,
                  model: str | None = None) -> tuple[T | None, Usage]:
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
            model=_model(model, MODEL_ENV, DEFAULT_MODEL), contents=prompt, config=config)
        usage = _usage_of(response)
        return schema.model_validate_json(response.text or ""), usage
    # Broad on purpose: callers must keep running on their rule path whatever goes wrong
    # here (network, quota, bad key, blocked or invalid answer); the reason is logged.
    except Exception as e:  # noqa: BLE001
        log.warning("Gemini %s request failed: %s", schema.__name__, e)
        return None, usage


def embed(texts: list[str], *, client=None, model: str | None = None
          ) -> tuple[list[list[float]] | None, Usage]:
    """Embedding vectors for texts, in order. (vectors, usage); vectors is None on failure."""
    if not texts:
        return [], Usage()
    usage = Usage(calls=1)
    try:
        response = (client or get_client()).models.embed_content(
            model=_model(model, EMBED_MODEL_ENV, DEFAULT_EMBED_MODEL), contents=list(texts))
        meta = getattr(response, "usage_metadata", None)
        usage.input_tokens = getattr(meta, "prompt_token_count", 0) or 0
        vectors = [list(e.values) for e in response.embeddings]
        if len(vectors) != len(texts):
            raise ValueError(f"{len(vectors)} vectors for {len(texts)} texts")
        return vectors, usage
    except Exception as e:  # noqa: BLE001  same reason as generate_json
        log.warning("Gemini embedding request failed: %s", e)
        return None, usage
