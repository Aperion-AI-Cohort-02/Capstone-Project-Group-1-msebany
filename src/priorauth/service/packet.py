"""The approved packet's PDF for GET /cases/{id}/packet.pdf.

save_packet stores packet.pdf with the other packet files right after approval. A packet
saved before that existed (or one whose PDF could not be rendered then) has none: it is
rendered here in memory from the database rows and returned, never written, so save_packet
stays the only writer of packet files.
"""

from __future__ import annotations

from priorauth.agents.packet_pdf import doc_names, render_packet_pdf
from priorauth.schemas import Approval, ApprovalDecision, Packet, Readiness
from priorauth.storage import Storage
from priorauth.storage.db import Database
from priorauth.tracing import traceable

PDF_NAME = "packet.pdf"


def _approved(db: Database, case_id: str) -> Approval:
    rows = [r for r in db.list_approvals(case_id) if r["decision"] == ApprovalDecision.APPROVED]
    if not rows:
        return Approval(decision=ApprovalDecision.APPROVED)
    last = rows[-1]
    return Approval(
        decision=ApprovalDecision.APPROVED,
        reviewer=last["reviewer"],
        note=last["note"],
        decided_at=last["decided_at"],
    )


def _trace_in(inputs: dict) -> dict:
    return {"case_id": inputs.get("case_id")}


def _trace_out(pdf: bytes | None) -> dict:
    return {"found": pdf is not None, "bytes": len(pdf) if pdf else 0}


@traceable(name="packet.serve_pdf", process_inputs=_trace_in, process_outputs=_trace_out)
def packet_pdf(storage: Storage, db: Database, case_id: str) -> bytes | None:
    """The approved packet's PDF, or None if the case has no approved packet."""
    row = db.get_packet(case_id)
    if row is None:
        return None
    stored = storage.get_packet_file(case_id, PDF_NAME)
    if stored is not None:
        return stored
    return render_packet_pdf(
        case_id,
        Packet.model_validate(row["packet"]),
        Readiness.model_validate(row["readiness"]),
        _approved(db, case_id),
        doc_names=doc_names(db.list_documents(case_id)),
    )
