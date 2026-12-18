"""GET /cases/{id}/documents/{doc_id}: one uploaded file, for the evidence viewer,
GET /cases/{id}/documents/{doc_id}/text?page=N: one page of it as the numbered lines intake
read (service/documents.py: read once, then cached in the database), and
GET /cases/{id}/injection-flags: the lines of all its documents that read like instructions
to an automated system (service/injection.py), for the review screen's warning.

The file's type was checked by its bytes at upload (PDF, DOCX, PNG, JPEG only) and it has a
random server-side name. It is sent with nosniff, so a browser never guesses another type,
and is not cached by shared caches.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from priorauth.api.deps import Runtime, case_row_dep, require, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.models import DocumentPage, InjectionFlag, InjectionFlags, NumberedLine
from priorauth.service.documents import DocumentTextError, document_page
from priorauth.service.injection import injection_flags
from priorauth.tracing import flush_traces

router = APIRouter(tags=["documents"])


@router.get(
    "/cases/{case_id}/documents/{doc_id}",
    dependencies=[Depends(require("cases:read"))],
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


@router.get(
    "/cases/{case_id}/documents/{doc_id}/text",
    dependencies=[Depends(require("cases:read"))],
    response_model=DocumentPage,
    responses={404: {}, 422: {}},
)
async def get_document_text(
    case_id: str,
    doc_id: int,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
    page: Annotated[
        int | None, Query(ge=1, description="Page from 1; omit for a DOCX (no pages).")
    ] = None,
) -> JSONResponse:
    try:
        found = await asyncio.to_thread(
            document_page,
            runtime.storage,
            runtime.db,
            runtime.work_dir,
            case_id,
            doc_id,
            page,
        )
    except DocumentTextError as exc:
        raise ApiError(exc.status, exc.code, exc.message) from None
    finally:
        await asyncio.to_thread(flush_traces)
    body = DocumentPage(
        document_id=found.document_id,
        name=found.name,
        page=found.page,
        page_count=found.page_count,
        lines=[NumberedLine.model_validate(ln) for ln in found.lines],
    )
    return JSONResponse(
        body.model_dump(mode="json"), headers={"Cache-Control": "private, no-store"}
    )


@router.get(
    "/cases/{case_id}/injection-flags",
    dependencies=[Depends(require("cases:read"))],
    response_model=InjectionFlags,
    responses={404: {}},
)
async def get_injection_flags(
    case_id: str,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> JSONResponse:
    """Instruction-like lines in the case's documents. Detection only: the pipeline already
    ignores them; this lets the reviewer see that a document tried."""
    try:
        scan = await asyncio.to_thread(
            injection_flags, runtime.storage, runtime.db, runtime.work_dir, case_id
        )
    finally:
        await asyncio.to_thread(flush_traces)
    body = InjectionFlags(
        case_id=case_id,
        checked=scan.checked,
        unread=scan.unread,
        flags=[
            InjectionFlag(
                document_id=h.document_id,
                name=h.name,
                original_name=h.original_name,
                page=h.page,
                line=h.line,
                excerpt=h.excerpt,
            )
            for h in scan.hits
        ],
    )
    return JSONResponse(
        body.model_dump(mode="json"), headers={"Cache-Control": "private, no-store"}
    )
