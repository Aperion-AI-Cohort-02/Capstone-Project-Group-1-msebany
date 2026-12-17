"""Instruction-like lines in a case's documents, for the review screen's warning
(GET /cases/{id}/injection-flags).

The lines are the same numbered lines intake cites and the evidence viewer shows
(service/documents.document_pages, cached in document_text), so a flag's (page, line) opens
the right place. Detection is safety/injection.py: deterministic patterns, no LLM.

A document that cannot be read is counted in `unread` rather than failing the whole request:
the warning is information for the reviewer, and the screen says when it could not check
every document. Traces carry counts only, never the flagged text.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from priorauth.safety.injection import find_instruction_lines
from priorauth.service.documents import document_pages
from priorauth.storage import Storage
from priorauth.storage.db import Database
from priorauth.tracing import traceable

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class InjectionHit:
    document_id: int
    name: str
    original_name: str | None
    page: int | None
    line: int
    excerpt: str


@dataclass(frozen=True)
class InjectionScan:
    checked: int
    unread: int
    hits: list[InjectionHit] = field(default_factory=list)


def _trace_in(inputs: dict) -> dict:
    return {"case_id": inputs.get("case_id")}


def _trace_out(out: InjectionScan) -> dict:  # counts only, never the text
    return {"checked": out.checked, "unread": out.unread, "flags": len(out.hits)}


@traceable(name="injection.scan", process_inputs=_trace_in, process_outputs=_trace_out)
def injection_flags(storage: Storage, db: Database, work_dir: Path, case_id: str) -> InjectionScan:
    """Every instruction-like line in the case's stored documents."""
    hits: list[InjectionHit] = []
    checked = unread = 0
    for row in db.list_documents(case_id):
        try:
            pages, _, _ = document_pages(storage, db, work_dir, case_id, row)
        except Exception as e:  # noqa: BLE001  one unreadable file must not hide the others
            log.warning("Injection scan could not read a document: %s", type(e).__name__)
            unread += 1
            continue
        checked += 1
        hits.extend(
            InjectionHit(row["id"], row["name"], row["original_name"], f.page, f.line, f.excerpt)
            for f in find_instruction_lines(pages)
        )
    return InjectionScan(checked, unread, hits)
