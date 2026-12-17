"""The approved packet: GET /cases/{id}/packet (JSON) and /packet.pdf.

Both answer 404 until a reviewer approved the case: only save_packet, after an "approved"
decision, writes the packets row and the packet files. The PDF (GAP-20) is the packet.pdf
save_packet stored; for an older packet without one, service/packet.py renders it in memory
(nothing is written here). It is sent as a download with nosniff and is never cached by
shared caches.
"""

from __future__ import annotations

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from priorauth.api.deps import CurrentUser, Runtime, case_row_dep, require, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.models import PacketResponse
from priorauth.api.routes._audit import record_case_event
from priorauth.schemas import Packet, Readiness
from priorauth.service.packet import packet_pdf
from priorauth.tracing import flush_traces

router = APIRouter(tags=["packet"])


def _approved_packet(runtime: Runtime, case_id: str) -> dict:
    row = runtime.db.get_packet(case_id)
    if row is None:
        raise ApiError(404, "packet_not_found", "This case has no approved packet.")
    return row


@router.get(
    "/cases/{case_id}/packet",
    dependencies=[Depends(require("packet:read"))],
    response_model=PacketResponse,
    responses={404: {}},
)
def get_packet(
    case_id: str,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> PacketResponse:
    row = _approved_packet(runtime, case_id)
    return PacketResponse(
        case_id=case_id,
        route=row["route"],
        packet=Packet.model_validate(row["packet"]),
        readiness=Readiness.model_validate(row["readiness"]),
        saved_at=row["saved_at"],
    )


@router.get(
    "/cases/{case_id}/packet.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}, 404: {}},
)
async def get_packet_pdf(
    request: Request,
    case_id: str,
    user: Annotated[CurrentUser, Depends(require("packet:read"))],
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> Response:
    try:
        pdf = await asyncio.to_thread(packet_pdf, runtime.storage, runtime.db, case_id)
    finally:
        await asyncio.to_thread(flush_traces)
    if pdf is None:
        raise ApiError(404, "packet_not_found", "This case has no approved packet.")
    record_case_event(request, user, "case.packet_downloaded", case_id)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="packet-{case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
