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
  falls back to its rule-based path. Thinking is set to LOW: Gemini 3 models think by
  default and thinking tokens share max_output_tokens with the answer, so deep thinking
  cut JSON answers off mid-string (the draft failed about half the time on case_001,
  ~3,800 of 4,000 tokens spent thinking). These calls restate decisions the rules made,
  so they need little reasoning. An answer cut off at the limit is logged as such.
- embed: vectors for a list of texts, or None on failure.
- Every call returns a Usage, so callers can add tokens to the run's guards and reports.
  output_tokens includes thinking tokens: they are billed and count against the limit.
- Tracing (LangSmith): each generate_content call is an LLM run "gemini.generate_content"
  showing the model, our system instruction and token counts, with the prompt replaced by
  its length: the intake prompt is a whole document, and document text never goes into
  traces. The answer is hidden the same way unless the caller passes trace_answer=True:
  drafts, intake facts and reviewer answers are built from case data, so a new caller is
  safe by default; only the coordinator (a step name and a reason) opts in. Each
  embed_content call is a "gemini.embed" run with only the model and counts. The masking
  is done per run (process_inputs, process_outputs), not by a LangSmith client: inside the
  graph a run is sent with the graph tracer's client, so a client-level mask (as
  langsmith's wrap_gemini would need) is bypassed. With tracing off both are no-ops.

Tests pass a fake client (tests/fakes.py::FakeGemini); nothing here is called without one
unless a key exists.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache, partial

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


def _finish_reason(response) -> str | None:
    """The first candidate's finish reason name (STOP, MAX_TOKENS, ...), or None."""
    candidates = getattr(response, "candidates", None) or []
    reason = getattr(candidates[0], "finish_reason", None) if candidates else None
    return getattr(reason, "name", None) or (str(reason) if reason is not None else None)


def _error_summary(e: Exception) -> str:
    """An error for the logs without its message: its type, plus the HTTP status code the
    google-genai errors carry (e.g. "ClientError 429")."""
    code = getattr(e, "code", None)
    return f"{type(e).__name__} {code}" if isinstance(code, int) else type(e).__name__


def _usage_of(response) -> Usage:
    meta = getattr(response, "usage_metadata", None)
    return Usage(
        input_tokens=getattr(meta, "prompt_token_count", 0) or 0,
        output_tokens=(getattr(meta, "candidates_token_count", 0) or 0)
        + (getattr(meta, "thoughts_token_count", 0) or 0),
        calls=1,
    )


def generate_json[T: BaseModel](
    prompt: str,
    schema: type[T],
    system: str,
    *,
    client=None,
    model: str | None = None,
    trace_answer: bool = False,
) -> tuple[T | None, Usage]:
    """Ask for a JSON answer matching schema. (answer, usage); answer is None on any failure.

    trace_answer=True shows the answer text in the trace; only for answers that can never
    hold case data (see the module docstring). The caller always gets the full answer."""
    usage = Usage(calls=1)
    try:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=schema.model_json_schema(),
            temperature=0,
            max_output_tokens=MAX_OUTPUT_TOKENS,
            thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        )
        response = _generate_content(
            client or get_client(), _model(model), prompt, config, trace_answer=trace_answer
        )
        usage = _usage_of(response)
        if _finish_reason(response) == "MAX_TOKENS":
            log.warning(
                "Gemini %s answer cut off at the output-token limit (%d output tokens)",
                schema.__name__,
                usage.output_tokens,
            )
            return None, usage
        return schema.model_validate_json(response.text or ""), usage
    # Broad on purpose: callers must keep running on their rule path whatever goes wrong
    # here (network, quota, bad key, blocked or invalid answer); the reason is logged.
    except Exception as e:  # noqa: BLE001
        # Type and status code only: the message of a validation error quotes the answer,
        # which is built from case data (priorauth.logs: no case content in logs).
        log.warning("Gemini %s request failed: %s", schema.__name__, _error_summary(e))
        return None, usage


# ---------------------------------------------------------------------------
# Tracing (see the module docstring)
# ---------------------------------------------------------------------------

GENERATE_RUN_NAME = "gemini.generate_content"
EMBED_RUN_NAME = "gemini.embed"


def _hidden(text) -> str:
    return f"[{len(text)} characters hidden]" if isinstance(text, str) else "[content hidden]"


def _generate_trace_inputs(inputs: dict) -> dict:
    """The prompt (case data) as its length; our own system instruction stays readable."""
    config = inputs.get("config")
    return {
        "messages": [
            {"role": "system", "content": getattr(config, "system_instruction", None)},
            {"role": "user", "content": _hidden(inputs.get("prompt"))},
        ],
        "model": inputs.get("model"),
    }


def _generate_trace_outputs(response, *, show_answer: bool = False) -> dict:
    """The answer (or its length) and token counts, in the format LangSmith shows for LLM
    runs."""
    usage = _usage_of(response)
    text = getattr(response, "text", None)
    return {
        "content": text if show_answer else _hidden(text),
        "role": "assistant",
        "usage_metadata": {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total,
        },
    }


def _generate_content(client, model: str, prompt: str, config, *, trace_answer: bool = False):
    """One generate_content call, traced; untraced without langsmith."""
    try:
        from langsmith import traceable
    except ImportError:
        return _call_generate_content(client, model, prompt, config)
    traced = traceable(
        run_type="llm",
        name=GENERATE_RUN_NAME,
        process_inputs=_generate_trace_inputs,
        process_outputs=partial(_generate_trace_outputs, show_answer=trace_answer),
    )(_call_generate_content)
    metadata = {
        "ls_provider": "google",
        "ls_model_type": "chat",
        "ls_model_name": model,
        "ls_temperature": getattr(config, "temperature", None),
        "ls_max_tokens": getattr(config, "max_output_tokens", None),
    }
    return traced(client, model, prompt, config, langsmith_extra={"metadata": metadata})


def _call_generate_content(client, model: str, prompt: str, config):
    return client.models.generate_content(model=model, contents=prompt, config=config)


def _embed_trace_inputs(inputs: dict) -> dict:
    return {"model": inputs.get("model"), "texts": len(inputs.get("texts") or [])}


def _embed_trace_outputs(response) -> dict:
    vectors = getattr(response, "embeddings", None) or []
    first = getattr(vectors[0], "values", None) if vectors else None
    return {"vectors": len(vectors), "dimensions": len(first or [])}


def _embed_content(client, model: str, texts: list[str]):
    """One embed_content call, traced (see the module docstring); untraced without langsmith."""
    try:
        from langsmith import traceable
    except ImportError:
        return _call_embed_content(client, model, list(texts))
    traced = traceable(
        run_type="embedding",
        name=EMBED_RUN_NAME,
        process_inputs=_embed_trace_inputs,
        process_outputs=_embed_trace_outputs,
    )(_call_embed_content)
    return traced(client, model, list(texts))


def _call_embed_content(client, model: str, texts: list[str]):
    return client.models.embed_content(model=model, contents=texts)


def embed(
    texts: list[str], *, client=None, model: str | None = None
) -> tuple[list[list[float]] | None, Usage]:
    """Embedding vectors for texts, in order. (vectors, usage); vectors is None on failure."""
    if not texts:
        return [], Usage()
    usage = Usage(calls=1)
    try:
        response = _embed_content(client or get_client(), _model(model, embedding=True), texts)
        meta = getattr(response, "usage_metadata", None)
        usage.input_tokens = getattr(meta, "prompt_token_count", 0) or 0
        vectors = [list(e.values) for e in response.embeddings]
        if len(vectors) != len(texts):
            raise ValueError(f"{len(vectors)} vectors for {len(texts)} texts")
        return vectors, usage
    except Exception as e:  # noqa: BLE001  same reason as generate_json
        log.warning("Gemini embedding request failed: %s", _error_summary(e))
        return None, usage
