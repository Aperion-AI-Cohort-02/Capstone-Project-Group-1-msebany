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
used by run_config); LangChain then adds no default tracer, and child runs (the Gemini runs
and our @traceable runs inside a node) are sent with the same client. With tracing off, or
without langsmith, there are no callbacks and nothing changes.

Our own functions are traced with traceable() below, always with process_inputs and
process_outputs that keep only ids, file names, counts and statuses: DocText, raw strings and
images are not schema objects, so the masking client would pass them through, and outside
the graph (eval scripts) a run is sent with LangSmith's default client, which masks nothing.

Also here: run_config (name, id, metadata and tags of a case's root run), trace_url,
send_feedback and flush_traces. trace_url and send_feedback never raise: tracing must not
break a request.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from typing import Any
from uuid import UUID

from pydantic import BaseModel

log = logging.getLogger(__name__)

ROOT_RUN_NAME = "prepare_case"  # the root run of a case's run up to the approval gate
APP_PACKAGE = "priorauth"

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


def tracing_on() -> bool:
    """True when LangSmith is installed and tracing is enabled (environment or context)."""
    try:
        from langsmith.utils import tracing_is_enabled
    except ImportError:
        return False
    return bool(tracing_is_enabled())


def flush_traces(timeout: float | None = None) -> None:
    """Send the queued runs now. Call at the end of a request or a CLI run (serverless!)."""
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers
    except ImportError:
        pass
    else:
        wait_for_all_tracers()  # LangChain tracers that send in background threads
    if masking_client.cache_info().currsize:
        masking_client().flush(timeout)


# ---------------------------------------------------------------------------
# Root run config, trace links, feedback
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def app_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(APP_PACKAGE)
    except PackageNotFoundError:
        return "unknown"


def run_config(
    case_id: str,
    *,
    run_id: UUID | None = None,
    run_name: str = ROOT_RUN_NAME,
    tags: Iterable[str] = (),
) -> dict[str, Any]:
    """Name, metadata and tags for a case's root run (LangChain RunnableConfig keys), plus
    our masking tracer while tracing is on. run_id becomes the trace id; pass it only for
    one graph call. Metadata holds ids and settings only, never case text."""
    from priorauth.config import get_settings

    settings = get_settings()
    config: dict[str, Any] = {
        "run_name": run_name,
        "metadata": {
            "case_id": case_id,
            "env": settings.env,
            "model": settings.gemini_model,
            "app_version": app_version(),
        },
        "tags": [settings.env, *tags],
    }
    if callbacks := graph_callbacks():
        config["callbacks"] = callbacks
    if run_id is not None:
        config["run_id"] = run_id
    return config


@lru_cache(maxsize=8)
def _project(project_name: str):
    """The LangSmith project (TracerSession) by name, read once per process."""
    return masking_client().read_project(project_name=project_name)


def _project_name(project_name: str | None) -> str:
    from priorauth.config import get_settings

    return project_name or get_settings().langsmith_project


def trace_url(run_id: UUID | str, project_name: str | None = None) -> str | None:
    """The LangSmith link of a root run (its trace), or None when tracing is off or the
    project cannot be read. Built from the project's own URL, so no run lookup is needed:
    the link works as soon as the run arrives."""
    if not tracing_on():
        return None
    try:
        base = _project(_project_name(project_name)).url
    except Exception as e:  # noqa: BLE001  a link is never worth failing a request
        log.warning("LangSmith trace link unavailable: %s", type(e).__name__)
        return None
    return f"{base}/r/{run_id}?poll=true" if base else None


def send_feedback(
    run_id: UUID | str,
    key: str,
    score: float,
    comment: str | None = None,
    project_name: str | None = None,
) -> bool:
    """Feedback on a trace (e.g. reviewer_decision 1/0). session_id is the project id, as
    LangSmith asks. True when sent; False when tracing is off or sending failed (logged)."""
    if not tracing_on():
        return False
    try:
        client = masking_client()
        client.create_feedback(
            run_id=run_id,
            trace_id=run_id,
            key=key,
            score=score,
            comment=comment,
            session_id=_project(_project_name(project_name)).id,
        )
    except Exception as e:  # noqa: BLE001  same reason as trace_url
        log.warning("LangSmith feedback %r not sent: %s", key, type(e).__name__)
        return False
    return True


# ---------------------------------------------------------------------------
# @traceable for our own functions, and what their runs may show
# ---------------------------------------------------------------------------


def traceable(
    *,
    name: str,
    process_inputs: Callable[[dict], dict],
    process_outputs: Callable[[Any], dict],
    run_type: str = "chain",
    metadata: dict | None = None,
) -> Callable:
    """langsmith.traceable when langsmith is installed, else a no-op decorator.
    process_inputs and process_outputs are required: see the module docstring."""
    try:
        from langsmith import traceable as ls_traceable
    except ImportError:
        return lambda fn: fn
    return ls_traceable(
        run_type=run_type,
        name=name,
        metadata=metadata,
        process_inputs=process_inputs,
        process_outputs=process_outputs,
    )


def doc_summary(doc: Any) -> dict:
    """A DocText (intake.text) without its text."""
    lines = getattr(doc, "lines", None) or []
    return {
        "file": getattr(doc, "file", None),
        "lines": len(lines),
        "ocr_lines": sum(1 for ln in lines if getattr(ln, "ocr", False)),
        "pages": getattr(doc, "page_count", None),
        "is_scan": getattr(doc, "is_scan", None),
        "is_image": getattr(doc, "is_image", None),
    }


def file_name(path: Any) -> str | None:
    """Only the last part of a path: folders can name a person on a real machine."""
    if path is None:
        return None
    from pathlib import Path

    return Path(str(path)).name


def facts_summary(facts: Iterable[Any]) -> dict:
    """Fact names and how many, never their values."""
    names = [getattr(f, "name", None) for f in facts or []]
    return {"facts": len(names), "names": sorted({n for n in names if n})}
