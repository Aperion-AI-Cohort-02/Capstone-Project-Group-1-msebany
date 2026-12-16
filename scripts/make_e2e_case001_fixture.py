"""Write frontend/e2e/fixtures/case_001.json: case_001 as the evidence viewer's e2e test sees it.

Why: the Playwright test (frontend/e2e/evidence-viewer.spec.ts) mocks the backend in the
browser, but its "is the right line highlighted" check is only worth something if the page
text and the citations are what the real system produces. So both come from the real code:
the citations from the real rules-only intake plus the rules engine (never gold.json), the
page lines from service.documents.numbered_pages over intake.tool.read_numbered, exactly what
GET /cases/{id}/documents/{doc_id}/text returns. Files get stable random-looking stored
names, as uploads do; citations are rewritten to them.

Run after an intake or rules change (offline, no key needed; the PNG needs Tesseract):
    python -m uv run --no-sync python scripts/make_e2e_case001_fixture.py
Synthetic data only.
"""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
from datetime import date
from pathlib import Path

os.environ.setdefault("PRIORAUTH_OFFLINE", "1")
os.environ.setdefault("LANGSMITH_TRACING", "false")

from priorauth.intake.tool import intake_documents, read_numbered  # noqa: E402
from priorauth.rules.engine import assess  # noqa: E402
from priorauth.service.documents import numbered_pages  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "data" / "cases" / "case_001" / "documents"
OUT = ROOT / "frontend" / "e2e" / "fixtures" / "case_001.json"
AS_OF = date(2026, 12, 1)
CONTENT_TYPES = {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def stored_name(original: str) -> str:
    return hashlib.sha256(original.encode()).hexdigest()[:16] + Path(original).suffix


def main() -> None:
    case_docs, facts = intake_documents(DOCS, use_llm=False)
    readiness = assess(facts, case_docs, AS_OF).model_dump(mode="json")
    by_original = {d.file: d for d in case_docs}

    documents, pages = [], {}
    for doc_id, path in enumerate(sorted(p for p in DOCS.iterdir() if p.is_file()), start=1):
        name = stored_name(path.name)
        doc, _, _ = read_numbered(path)
        info = by_original[path.name]
        documents.append(
            {
                "id": doc_id,
                "name": name,
                "original_name": path.name,
                "content_type": CONTENT_TYPES.get(path.suffix)
                or mimetypes.guess_type(path.name)[0],
                "size": path.stat().st_size,
                "doc_type": info.doc_type.value,
                "page_count": doc.page_count,
                "is_scan": doc.is_scan,
            }
        )
        pages[str(doc_id)] = {
            # key "none" = a DOCX's lines (no ?page=), as the endpoint serves them
            str(p["page"]).lower(): {
                "document_id": doc_id,
                "name": name,
                "page": p["page"],
                "page_count": doc.page_count,
                "lines": p["lines"],
            }
            for p in numbered_pages(doc)
        }

    for criterion in readiness["criteria"]:
        for ref in criterion.get("evidence") or []:
            ref["file"] = stored_name(ref["file"])

    OUT.parent.mkdir(parents=True, exist_ok=True)
    body = {"case_id": "case_001", "documents": documents, "readiness": readiness, "pages": pages}
    OUT.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    refs = sum(len(c.get("evidence") or []) for c in readiness["criteria"])
    print(f"wrote {OUT.relative_to(ROOT)}: {len(documents)} documents, {refs} citations")


if __name__ == "__main__":
    main()
