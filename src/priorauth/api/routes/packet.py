"""The approved packet: GET /cases/{id}/packet (JSON) and /packet.pdf.

Both answer 404 until a reviewer approved the case: only save_packet, after an "approved"
decision, writes the packets row. The PDF is rendered by P-35 (GAP-20); until then an
approved case's /packet.pdf answers 501.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from priorauth.api.deps import Runtime, case_row_dep, runtime_dep
from priorauth.api.errors import ApiError
from priorauth.api.models import PacketResponse
from priorauth.schemas import Packet, Readiness

router = APIRouter(tags=["packet"])


def _approved_packet(runtime: Runtime, case_id: str) -> dict:
    row = runtime.db.get_packet(case_id)
    if row is None:
        raise ApiError(404, "packet_not_found", "This case has no approved packet.")
    return row


@router.get("/cases/{case_id}/packet", response_model=PacketResponse, responses={404: {}})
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
    responses={200: {"content": {"application/pdf": {}}}, 404: {}, 501: {}},
)
def get_packet_pdf(
    case_id: str,
    runtime: Annotated[Runtime, Depends(runtime_dep)],
    _row: Annotated[dict, Depends(case_row_dep)],
) -> Response:
    _approved_packet(runtime, case_id)
    raise ApiError(501, "not_implemented", "The packet PDF is not available yet.")
