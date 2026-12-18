"""POST /cases/{id}/chat: a reviewer question about a case waiting at the approval gate.

The answer comes from agents/reviewer.answer_reviewer (Gemini, or the rule engine without a
key): every sentence cites a fact ID or policy clause that exists, or it is dropped. Asking
changes nothing but the chat log, so "approve this" in a question cannot approve anything.
The question takes the same per-case lock as a run or a decision, so it never races either.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from priorauth.api import limits
from priorauth.api.deps import CurrentUser, Runtime, case_row_dep, require, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import ChatRequest
from priorauth.api.routes._audit import record_case_event
from priorauth.schemas import ReviewerMessage
from priorauth.service.cases import chat
from priorauth.tracing import flush_traces

router = APIRouter(tags=["chat"])


@router.post(
    "/cases/{case_id}/chat",
    response_model=ReviewerMessage,
    responses={404: {}, 409: {}, 422: {}, 429: {}},
)
@limiter.limit(limits.CHAT)
async def post_chat(
    request: Request,
    case_id: str,
    body: ChatRequest,
    user: Annotated[CurrentUser, Depends(require("chat:ask"))],
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> ReviewerMessage:
    previous = runtime.db.claim_run(case_id)
    if previous is None:
        raise ApiError(409, "run_in_progress", "A run for this case is in progress.")
    try:
        message = await chat(runtime.graph, runtime.db, case_id, body.question)
    except ValueError:
        raise ApiError(
            409, "not_waiting_for_approval", "Questions can be asked only at the approval step."
        ) from None
    finally:
        runtime.db.set_status(case_id, previous)  # asking never changes the case's status
        await asyncio.to_thread(flush_traces)
    record_case_event(request, user, "case.chat_asked", case_id)  # never the question or answer
    return message
