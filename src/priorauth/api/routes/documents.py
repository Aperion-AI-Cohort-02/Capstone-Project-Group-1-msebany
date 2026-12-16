"""GET /cases/{id}/documents/{doc_id}: one uploaded file, for the evidence viewer.

The file's type was checked by its bytes at upload (PDF, DOCX, PNG, JPEG only) and it has a
random server-side name. It is sent with nosniff, so a browser never guesses another type,
and is not cached by shared caches.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from priorauth.api.deps import Runtime, case_row_dep, runtime_dep
from priorauth.api.errors import ApiError

router = APIRouter(tags=["documents"])


@router.get(
    "/cases/{case_id}/documents/{doc_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}, 404: {}},
)
async def get_document(
    case_id: str,
    doc_id: int,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> Response:
    row = runtime.db.get_document(case_id, doc_id)
    data = (
        await asyncio.to_thread(runtime.storage.get_document, case_id, row["name"])
        if row is not None
        else None
    )
    if data is None:
        raise ApiError(404, "document_not_found", "No document with this id in this case.")
    return Response(
        content=data,
        media_type=row["content_type"] or "application/octet-stream",
        headers={
            "Content-Disposition": f'inline; filename="{row["name"]}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
