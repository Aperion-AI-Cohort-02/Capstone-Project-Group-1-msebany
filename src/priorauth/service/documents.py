"""A stored document's numbered lines, for the evidence viewer (GET .../documents/{id}/text).

The lines are the ones intake cites: intake.tool.read_numbered (read_document, then the NPI
retry), so a citation's (page, line) points at the same text here. They are read once per
document and kept in the database (document_text); a later request reads only the database.
OCR results also stay in the on-disk OCR cache, so even a re-read does not OCR again.

A cached row is used while it is newer than the document row: re-uploading a file under the
same name (documents.uploaded_at moves) makes the next request read the file again.

PDF and image lines are numbered within each page (pages 1..page_count, a page with no text
has no lines); DOCX lines are numbered across the whole document, as one page None.
Everything returned is untrusted document text: the caller shows it as plain text only.
"""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from priorauth.intake import text as text_mod
from priorauth.intake.tool import read_numbered
from priorauth.storage import Storage
from priorauth.storage.db import Database
from priorauth.tracing import traceable


class DocumentTextError(Exception):
    """A request the evidence viewer cannot be served for; status and code go to the API."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class PageText:
    document_id: int
    name: str
    page: int | None
    page_count: int
    lines: list[dict[str, Any]]  # [{"number": int, "text": str, "ocr": bool}]
    from_cache: bool


def numbered_pages(doc: text_mod.DocText) -> list[dict[str, Any]]:
    """The document's lines grouped by page, in the shape stored in document_text."""

    def line(ln: text_mod.Line) -> dict[str, Any]:
        return {"number": ln.number, "text": ln.text, "ocr": ln.ocr}

    if doc.lines and all(ln.page is None for ln in doc.lines):  # DOCX: no pages
        return [{"page": None, "lines": [line(ln) for ln in doc.lines]}]
    return [
        {"page": p, "lines": [line(ln) for ln in doc.lines if (ln.page or 1) == p]}
        for p in range(1, max(doc.page_count, 1) + 1)
    ]


def _read(work_dir: Path, name: str, data: bytes) -> tuple[list[dict[str, Any]], int]:
    """Read the bytes as intake would. The file keeps its stored name (its suffix picks the
    reader) in a throwaway folder under the writable work dir."""
    work_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work_dir) as tmp:
        path = Path(tmp) / name
        path.write_bytes(data)
        doc, _, _ = read_numbered(path)
    return numbered_pages(doc), doc.page_count


def _trace_in(inputs: dict) -> dict:
    return {k: inputs.get(k) for k in ("case_id", "doc_id", "page")}


def _trace_out(out: PageText) -> dict:  # counts only, never the text
    return {
        "page": out.page,
        "page_count": out.page_count,
        "lines": len(out.lines),
        "from_cache": out.from_cache,
    }


def document_pages(
    storage: Storage, db: Database, work_dir: Path, case_id: str, row: dict[str, Any]
) -> tuple[list[dict[str, Any]], int, bool]:
    """Every page of a document row as (pages, page_count, from_cache), read once and then
    kept in document_text. Also used by service/injection.py, so both read the same lines."""
    doc_id = row["id"]
    cached = db.get_document_text(doc_id)
    if cached is not None and cached["created_at"] >= row["uploaded_at"]:
        return cached["pages"], cached["page_count"], True
    data = storage.get_document(case_id, row["name"])
    if data is None:
        raise DocumentTextError(404, "document_not_found", "No document with this id in this case.")
    pages, page_count = _read(Path(work_dir), row["name"], data)
    db.put_document_text(doc_id, hashlib.sha256(data).hexdigest(), page_count, pages)
    return pages, page_count, False


@traceable(name="documents.page_text", process_inputs=_trace_in, process_outputs=_trace_out)
def document_page(
    storage: Storage,
    db: Database,
    work_dir: Path,
    case_id: str,
    doc_id: int,
    page: int | None,
) -> PageText:
    """One page of a case's document as numbered lines (page None: a DOCX's lines)."""
    row = db.get_document(case_id, doc_id)
    if row is None:
        raise DocumentTextError(404, "document_not_found", "No document with this id in this case.")
    pages, page_count, from_cache = document_pages(storage, db, work_dir, case_id, row)

    paged = not (len(pages) == 1 and pages[0]["page"] is None)
    if page is None and paged:
        raise DocumentTextError(422, "page_required", "This document has pages: give a page.")
    found = next((p for p in pages if p["page"] == page), None)
    if found is None:
        raise DocumentTextError(404, "page_out_of_range", "This document has no such page.")
    return PageText(doc_id, row["name"], page, page_count, found["lines"], from_cache)
