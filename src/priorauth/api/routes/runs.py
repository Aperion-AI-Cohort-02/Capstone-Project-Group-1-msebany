"""POST /cases/{id}/runs (Server-Sent Events) and GET /cases/{id}/status.

Why the run happens inside the request: on Vercel, work started after a response is sent
is not guaranteed to keep running. So the request stays open while the graph runs and
streams progress; the checkpointer saves every step, so a dropped connection loses nothing
(the next POST continues). One run per case: the database lock (Database.claim_run) turns a
second concurrent request into 409 before any event is sent.

Events: run_started {case_id, run_id, trace_url}, step_finished {case_id, node},
awaiting_approval | finished {case_id}, or error {case_id, message}. Ids and node names
only: never document text or the letter.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from priorauth.api import limits
from priorauth.api.deps import CurrentUser, Runtime, case_row_dep, require, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import RunStatusResponse
from priorauth.api.routes._audit import record_case_event
from priorauth.service import runs
from priorauth.service.cases import run_events
from priorauth.service.runs import StepEvent
from priorauth.tracing import flush_traces, trace_url

log = logging.getLogger(__name__)
router = APIRouter(tags=["runs"])

RUN_FAILED = "The run failed. You can retry; finished steps are kept."


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _event_data(event: StepEvent) -> dict:
    data: dict = {"case_id": event.case_id}
    if event.kind == "run_started":
        data["run_id"] = event.run_id
        data["trace_url"] = await asyncio.to_thread(trace_url, event.run_id)
    elif event.kind == "step_finished":
        data["node"] = event.node
    return data


async def stream_run(runtime: Runtime, case_id: str) -> AsyncIterator[str]:
    """The SSE body. The case is already claimed; run_events releases it (sets the final
    status) whatever happens, and traces are flushed before the request ends."""
    # One log line per event, ids passed per line (priorauth.logs): a log_context block cannot
    # span this async generator's yields. Node names and ids only, never case content.
    ids: dict = {"case_id": case_id}
    try:
        async for event in run_events(
            runtime.graph, runtime.storage, runtime.db, case_id, runtime.work_dir
        ):
            if event.kind == "run_started":
                ids = {**ids, "run_id": event.run_id, "trace_id": event.run_id}
            log.info("run %s%s", event.kind, f" {event.node}" if event.node else "", extra=ids)
            yield sse(event.kind, await _event_data(event))
    except Exception as e:  # noqa: BLE001  reported as an event; the status is "error"
        log.error("run failed for %s: %s", case_id, type(e).__name__, extra=ids)
        yield sse("error", {"case_id": case_id, "message": RUN_FAILED})
    finally:
        await asyncio.to_thread(flush_traces)


@router.post(
    "/cases/{case_id}/runs",
    response_class=StreamingResponse,
    responses={
        200: {"content": {"text/event-stream": {}}, "description": "Server-Sent Events"},
        404: {},
        409: {},
        429: {},
    },
)
@limiter.limit(limits.RUN)
async def post_run(
    request: Request,
    case_id: str,
    user: Annotated[CurrentUser, Depends(require("runs:start"))],
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> StreamingResponse:
    """Run (or continue) the case's graph until the approval gate, streaming progress."""
    if runtime.db.claim_run(case_id) is None:
        raise ApiError(409, "run_in_progress", "A run for this case is already in progress.")
    record_case_event(request, user, "case.run_started", case_id)
    return StreamingResponse(
        stream_run(runtime, case_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/cases/{case_id}/status",
    dependencies=[Depends(require("cases:read"))],
    response_model=RunStatusResponse,
    responses={404: {}},
)
def get_status(
    case_id: str,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    row: Annotated[dict, Depends(case_row_dep)],
) -> RunStatusResponse:
    st = runs.status(runtime.graph, case_id)
    return RunStatusResponse(
        case_id=case_id,
        status=row["status"],
        run_status=st.status,
        current_step=st.current_step,
        steps=st.steps,
    )
