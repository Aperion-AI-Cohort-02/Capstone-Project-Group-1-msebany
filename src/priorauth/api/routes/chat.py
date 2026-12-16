"""POST /cases/{id}/chat: reviewer questions with cited answers. Not built yet (P-25, GAP-18):
it answers 501 after the usual checks (key, case, body), so the frontend can wire it now."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from priorauth.api import limits
from priorauth.api.deps import case_row_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import limiter
from priorauth.api.models import ChatRequest
from priorauth.schemas import ReviewerMessage

router = APIRouter(tags=["chat"])


@router.post(
    "/cases/{case_id}/chat",
    response_model=ReviewerMessage,
    responses={404: {}, 422: {}, 429: {}, 501: {}},
)
@limiter.limit(limits.CHAT)
def post_chat(
    request: Request,
    case_id: str,
    body: ChatRequest,
    _row: Annotated[dict, Depends(case_row_dep)],
) -> ReviewerMessage:
    raise ApiError(501, "not_implemented", "Reviewer chat is not available yet.")
