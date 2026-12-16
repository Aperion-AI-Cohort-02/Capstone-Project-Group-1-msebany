"""POST /cases/{id}/approval: the reviewer's decision resumes the graph at the gate.

The reviewer is the X-Reviewer header (the login), never the body. Only "approved" leads to
save_packet, which writes the packet files and rows; rejected and changes_requested save
nothing. The decision takes the same per-case lock as a run, so it can never race one.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from priorauth.api import limits
from priorauth.api.deps import Runtime, case_row_dep, reviewer_dep, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import ApprovalRequest, CaseDetail
from priorauth.api.routes.cases import load_case_detail
from priorauth.schemas import ApprovalDecision
from priorauth.service.cases import decide, run_status_name
from priorauth.tracing import flush_traces

log = logging.getLogger(__name__)
router = APIRouter(tags=["approval"])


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
    reviewer: Annotated[str, Depends(reviewer_dep)],
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> CaseDetail:
    previous = runtime.db.claim_run(case_id)
    if previous is None:
        raise ApiError(409, "run_in_progress", "A run for this case is in progress.")
    try:
        await decide(
            runtime.graph,
            runtime.db,
            case_id,
            ApprovalDecision(body.decision),
            reviewer,
            (body.note or "").strip() or None,
        )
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
