"""LangSmith tracing for graph runs, with the case state masked.

Why: LangGraph traces every node with the whole CaseState as input and its update as output.
The state holds document text, fact values, quotes, the letter and the reviewer chat, and
document text never goes into traces. So graph runs are sent through our own LangSmith client
whose hide_inputs / hide_outputs rewrite every priorauth.schemas object before it leaves the
process:

- Kept: enums (statuses, routes, steps, decisions), numbers, bools, dates, and the str fields
  in KEEP_TEXT (ids, file names, clause ids, labels, our own error messages).
- Hidden: every other str, shown as "[N characters hidden]", and Fact.value whatever its type.
  Fail closed: a text field added to a schema later is hidden until it is listed in KEEP_TEXT.
- Run errors keep only the exception type (mask_error): an exception's repr can hold state.
- Everything else passes through unchanged. Gemini runs reach the client as plain dicts
  already masked by gemini.py (prompt length, answer, tokens), so they look the same.

The client is installed as an explicit LangChainTracer in the graph config (graph_callbacks,
used by service/runs.thread_config); LangChain then adds no default tracer, and child runs
(the Gemini runs inside a node) are sent with the same client. With tracing off, or without
langsmith, there are no callbacks and nothing changes.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from typing import Any

from pydantic import BaseModel

SCHEMAS_MODULE = "priorauth.schemas"

# str fields (or list[str] fields) inside schema objects that stay visible.
KEEP_TEXT = frozenset(
    {
        "case_id",
        "case_dir",
        "file",
        "name",  # Fact.name: the fact's name, not its value
        "clause_id",
        "policy_id",
        "policy_clause",
        "policy_clauses",
        "attachments",
        "citations",
        "label",
        "model_name",
        "feature",
        "role",
        "errors",  # the coordinator's own stop reasons
    }
)
# Fields hidden whatever their type (a fact's value may be a date or a number).
ALWAYS_HIDDEN = frozenset({"value"})
# Keys of the reviewer's resume payload (Command(resume=...)) that are free text.
RESUME_HIDDEN = frozenset({"reviewer", "note"})


def _hidden(value: Any) -> str:
    if isinstance(value, str):
        return f"[{len(value)} characters hidden]"
    return "[hidden]"


def _field(name: str, value: Any) -> Any:
    """One field of a schema object (or one item of a list field)."""
    if name in ALWAYS_HIDDEN:
        return None if value is None else _hidden(value)
    if value is None or isinstance(value, Enum | bool | int | float | date | datetime):
        return value
    if isinstance(value, BaseModel):
        return mask(value)
    if isinstance(value, list | tuple):
        return [_field(name, v) for v in value]
    if isinstance(value, str) and name in KEEP_TEXT:
        return value
    return _hidden(value)


def mask(obj: Any) -> Any:
    """obj with every priorauth.schemas object in it masked (see the module docstring)."""
    if isinstance(obj, BaseModel):
        if type(obj).__module__ != SCHEMAS_MODULE:
            return obj
        return {name: _field(name, getattr(obj, name)) for name in type(obj).model_fields}
    if isinstance(obj, dict):
        return {k: mask(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [mask(v) for v in obj]
    if type(obj).__name__ == "Command" and type(obj).__module__.startswith("langgraph"):
        return _mask_command(obj)
    return obj


def _mask_command(command: Any) -> dict:
    resume = command.resume
    if isinstance(resume, dict):
        resume = {
            k: _hidden(v) if k in RESUME_HIDDEN and v is not None else mask(v)
            for k, v in resume.items()
        }
    return {"resume": mask(resume)}


def mask_payload(payload: dict) -> dict:
    """hide_inputs / hide_outputs for the LangSmith client."""
    return mask(payload)


def mask_error(error: Any) -> Any:
    """A run's error string: the exception type only. The rest is the exception's repr and
    can carry state (await_approval's GraphInterrupt holds the letter; a ValidationError
    holds the values it rejected)."""
    if not isinstance(error, str) or not error:
        return error
    head = error.lstrip().split("(", 1)[0].split(":", 1)[0].split("\n", 1)[0].strip()
    return f"{head} [{len(error)} characters hidden]"


def make_masking_client(**kwargs):
    """A LangSmith Client with the masks above. kwargs go to Client (tests pass a fake URL)."""
    from langsmith import Client

    class MaskingClient(Client):
        # Client applies hide_inputs / hide_outputs but not to errors (those only go through
        # an anonymizer, which would replace the typed masks with JSON-only ones).
        def _hide_run_error(self, error: Any) -> Any:
            return mask_error(error)

    return MaskingClient(hide_inputs=mask_payload, hide_outputs=mask_payload, **kwargs)


@lru_cache(maxsize=1)
def masking_client():
    """The LangSmith client graph runs are sent with (endpoint and key from the environment)."""
    return make_masking_client()


def graph_callbacks() -> list:
    """Callbacks for a graph call: our masking tracer while tracing is on, else none."""
    try:
        from langchain_core.tracers import LangChainTracer
        from langsmith.utils import tracing_is_enabled
    except ImportError:
        return []
    if not tracing_is_enabled():
        return []
    return [LangChainTracer(client=masking_client())]


def flush_traces(timeout: float | None = None) -> None:
    """Send the queued graph runs now. Call at the end of a request or a CLI run."""
    if masking_client.cache_info().currsize:
        masking_client().flush(timeout)
