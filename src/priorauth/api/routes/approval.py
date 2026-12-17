"""POST /cases/{id}/approval: the reviewer's decision resumes the graph at the gate.

The reviewer is the X-Reviewer header (the login), never the body. Only "approved" leads to
save_packet, which writes the packet files and rows; rejected and changes_requested save
nothing. The decision takes the same per-case lock as a run, so it can never race one.

After a decision is saved, LangSmith feedback "reviewer_decision" (1 approved, 0 otherwise,
the note as comment) goes to the case's latest trace, so runs can be scored against the
reviewer. A failure to send it is logged and never breaks the request.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from priorauth.api import limits
from priorauth.api.deps import (
    CurrentUser,
    Runtime,
    case_row_dep,
    require,
    reviewer_dep,
    runtime_dep,
)
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import ApprovalRequest, CaseDetail
from priorauth.api.routes._audit import record_case_event
from priorauth.api.routes._feedback import send_feedback_safely
from priorauth.api.routes.cases import load_case_detail
from priorauth.schemas import ApprovalDecision
from priorauth.service.cases import decide, run_status_name
from priorauth.tracing import flush_traces, send_feedback

log = logging.getLogger(__name__)
router = APIRouter(tags=["approval"])

DECISION_KEY = "reviewer_decision"


@router.post(
    "/cases/{case_id}/approval",
    response_model=CaseDetail,
    responses={404: {}, 409: {}, 422: {}, 429: {}},
)
@limiter.limit(limits.APPROVAL)
async def post_approval(
    request: Request,
    case_id: str,
    body: ApprovalRequest,
    user: Annotated[CurrentUser, Depends(require("cases:decide"))],
    reviewer: Annotated[str, Depends(reviewer_dep)],
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> CaseDetail:
    previous = runtime.db.claim_run(case_id)
    if previous is None:
        raise ApiError(409, "run_in_progress", "A run for this case is in progress.")
    note = (body.note or "").strip() or None
    try:
        await decide(
            runtime.graph,
            runtime.db,
            case_id,
            ApprovalDecision(body.decision),
            reviewer,
            note,
        )
        record_case_event(request, user, "case.decided", case_id, decision=body.decision)
        await _send_decision(runtime, case_id, body.decision, note)
    except ValueError:  # not waiting at the gate: nothing changed, give the lock back
        runtime.db.set_status(case_id, previous)
        raise ApiError(
            409, "not_waiting_for_approval", "This case is not waiting for a decision."
        ) from None
    except Exception:
        runtime.db.set_status(case_id, run_status_name(runtime.graph, case_id))
        raise
    finally:
        await asyncio.to_thread(flush_traces)
    return await asyncio.to_thread(load_case_detail, runtime, case_id)


async def _send_decision(runtime: Runtime, case_id: str, decision: str, note: str | None) -> None:
    """reviewer_decision on the case's latest trace: 1 approved, 0 otherwise, the note as the
    comment. After the decision is saved; nothing here can fail the request."""
    try:
        run_id = runtime.db.latest_run_id(case_id)
    except Exception as e:  # noqa: BLE001  the decision is already saved
        log.warning("No run id for reviewer_decision: %s", type(e).__name__)
        return
    if run_id is None:
        return
    score = 1.0 if decision == ApprovalDecision.APPROVED.value else 0.0
    await send_feedback_safely(send_feedback, run_id, DECISION_KEY, score, note)
