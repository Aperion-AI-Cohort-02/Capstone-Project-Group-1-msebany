"""POST /cases/{id}/feedback: thumbs up/down (+ comment) on the case's latest run, sent to
LangSmith as "user_feedback"; an optional correction (what the output should have been) is
sent as "correction" (score 0, the text as comment). Sending never breaks the request: with
tracing off or LangSmith down it is logged and the answer is still 204."""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from priorauth.api import limits
from priorauth.api.deps import Runtime, case_row_dep, require, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import FeedbackRequest
from priorauth.api.routes._feedback import send_feedback_safely
from priorauth.tracing import flush_traces, send_feedback

router = APIRouter(tags=["feedback"])

FEEDBACK_KEY = "user_feedback"
CORRECTION_KEY = "correction"


@router.post(
    "/cases/{case_id}/feedback",
    dependencies=[Depends(require("feedback:send"))],
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={404: {}, 409: {}, 422: {}, 429: {}},
)
@limiter.limit(limits.FEEDBACK)
async def post_feedback(
    request: Request,
    case_id: str,
    body: FeedbackRequest,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> Response:
    run_id = runtime.db.latest_run_id(case_id)
    if run_id is None:
        raise ApiError(409, "no_run", "This case has not been run yet.")
    try:
        await send_feedback_safely(
            send_feedback, run_id, FEEDBACK_KEY, float(body.score), body.comment
        )
        correction = (body.correction or "").strip()
        if correction:
            await send_feedback_safely(send_feedback, run_id, CORRECTION_KEY, 0.0, correction)
    finally:
        await asyncio.to_thread(flush_traces)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
