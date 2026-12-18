"""Structured logs (P-55, GAP-29): one JSON object per line in deployed environments.

- configure_logging(settings) sets up the root logger once, and routes uvicorn's error and
  access loggers through the same handler. PRIORAUTH_LOG_FORMAT: "json", "text" or "auto"
  (JSON when PRIORAUTH_ENV is production or preview, readable text otherwise).
- Every line carries case_id, run_id, trace_id and request_id when they are known. They come
  from context variables set with log_context(...): by the API for the request (request_id,
  and case_id when the path has one) and by service.runs while a graph run executes (run_id;
  trace_id is the same value, because a run's id is its LangSmith trace id).
  Context variables follow the work into the threads the API and service.runs start
  (both copy the context), so a line logged inside a graph step still carries the ids.
- Never log document text, names or other case content: log ids, error types and counts.
  The formatter does not try to redact, so a message must be safe when it is written.
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

CONTEXT_FIELDS = ("case_id", "run_id", "trace_id", "request_id")
_context: dict[str, ContextVar[str | None]] = {
    name: ContextVar(f"priorauth_log_{name}", default=None) for name in CONTEXT_FIELDS
}
_HANDLER_NAME = "priorauth"
DEPLOYED_ENVS = frozenset({"production", "preview"})
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


@contextmanager
def log_context(**ids: Any) -> Iterator[None]:
    """Attach ids (case_id, run_id, trace_id, request_id) to every log line written inside
    the block, in this context and in threads started from it. None values are skipped."""
    tokens = []
    for name, value in ids.items():
        if name not in _context:
            raise ValueError(f"unknown log context field {name!r}")
        if value is not None:
            tokens.append((name, _context[name].set(str(value))))
    try:
        yield
    finally:
        for name, token in reversed(tokens):
            _context[name].reset(token)


def current_context() -> dict[str, str]:
    """The ids set by enclosing log_context blocks."""
    return {name: v for name, var in _context.items() if (v := var.get()) is not None}


class ContextFilter(logging.Filter):
    """Copies the current log context onto each record (record.case_id, ...)."""

    def filter(self, record: logging.LogRecord) -> bool:
        for name, var in _context.items():
            if getattr(record, name, None) is None:
                setattr(record, name, var.get())
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line: time (UTC, ISO 8601), level, logger, message, the context ids
    that are set, and for an exception its type and traceback."""

    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for name in CONTEXT_FIELDS:
            value = getattr(record, name, None)
            if value is not None:
                line[name] = value
        if record.exc_info:
            line["error"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            line["traceback"] = self.formatException(record.exc_info)
        return json.dumps(line, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    """Readable local lines, with the ids that are set in brackets."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s%(ids)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        ids = [f"{n}={getattr(record, n)}" for n in CONTEXT_FIELDS if getattr(record, n, None)]
        record.ids = f" [{' '.join(ids)}]" if ids else ""
        return super().format(record)


def use_json(log_format: str, env: str) -> bool:
    if log_format == "json":
        return True
    if log_format == "text":
        return False
    return env in DEPLOYED_ENVS


def configure_logging(settings) -> logging.Handler:
    """Install the priorauth handler on the root logger (replacing an earlier one, so calling
    this again is safe) and send uvicorn's loggers through it. Returns the handler."""
    handler = logging.StreamHandler(sys.stdout)
    handler.set_name(_HANDLER_NAME)
    handler.addFilter(ContextFilter())
    handler.setFormatter(
        JsonFormatter() if use_json(settings.log_format, settings.env) else TextFormatter()
    )
    root = logging.getLogger()
    for old in [h for h in root.handlers if h.get_name() == _HANDLER_NAME]:
        root.removeHandler(old)
    root.addHandler(handler)
    if root.level == logging.NOTSET or root.level > logging.INFO:
        root.setLevel(logging.INFO)
    for name in UVICORN_LOGGERS:
        uv = logging.getLogger(name)
        uv.handlers = []
        uv.propagate = True
    return handler
