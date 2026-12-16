"""GET /cases/{id}/documents/{doc_id}: the stored file, scoped to its case; and
GET .../documents/{doc_id}/text: its numbered lines, as intake cites them."""

import json

import pytest

from priorauth.intake import text as text_mod
from priorauth.intake import tool as tool_mod
from priorauth.intake.text import tesseract_available
from priorauth.service import documents as documents_service

from .support import CASE_001, assert_error


def test_document_is_served_with_its_type(api):
    case_id = api.new_case()
    doc = next(d for d in api.db.list_documents(case_id) if d["content_type"] == "application/pdf")
    r = api.get(f"/cases/{case_id}/documents/{doc['id']}")
    assert r.status_code == 200
    assert r.content == api.storage.get_document(case_id, doc["name"])
    assert r.content.startswith(b"%PDF")
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["content-disposition"] == f'inline; filename="{doc["name"]}"'
    assert "no-store" in r.headers["cache-control"]


def test_a_document_of_another_case_is_404(api):
    a, b = api.new_case(), api.new_case()
    doc_id = api.db.list_documents(a)[0]["id"]
    assert_error(api.get(f"/cases/{b}/documents/{doc_id}"), 404, "document_not_found")


def test_unknown_document_and_case_are_404(api):
    case_id = api.new_case()
    assert_error(api.get(f"/cases/{case_id}/documents/99999"), 404, "document_not_found")
    assert_error(api.get("/cases/case_404/documents/1"), 404, "case_not_found")
    assert_error(api.get(f"/cases/{case_id}/documents/abc"), 422, "invalid_request")


def test_a_row_whose_file_is_gone_is_404(api):
    case_id = api.new_case()
    doc = api.db.list_documents(case_id)[0]
    (api.storage.cases_dir / case_id / "documents" / doc["name"]).unlink()
    assert_error(api.get(f"/cases/{case_id}/documents/{doc['id']}"), 404, "document_not_found")


# --- GET /cases/{id}/documents/{doc_id}/text: numbered lines for the evidence viewer -------


def _doc_by_original(api, case_id: str, original: str) -> dict:
    return next(d for d in api.db.list_documents(case_id) if d["original_name"] == original)


def _text(api, case_id: str, doc_id: int, page: int | None = None):
    query = f"?page={page}" if page is not None else ""
    return api.get(f"/cases/{case_id}/documents/{doc_id}/text{query}")


@pytest.fixture
def ocr_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(text_mod, "DEFAULT_CACHE", tmp_path / "ocr")


def test_a_pdf_page_comes_as_numbered_lines(api, ocr_cache):
    case_id = api.new_case()
    doc = _doc_by_original(api, case_id, "referral_order.pdf")
    r = _text(api, case_id, doc["id"], 1)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "private, no-store"
    body = r.json()
    assert (body["document_id"], body["name"], body["page"]) == (doc["id"], doc["name"], 1)
    assert body["page_count"] >= 1
    numbers = [ln["number"] for ln in body["lines"]]
    assert numbers == list(range(1, len(numbers) + 1))
    assert "CPT 72148" in body["lines"][9]["text"]  # sources.json: cpt_code is line 10
    assert not any(ln["ocr"] for ln in body["lines"])


def test_a_docx_has_no_pages(api, ocr_cache):
    case_id = api.new_case()
    doc = _doc_by_original(api, case_id, "clinical_note.docx")
    body = _text(api, case_id, doc["id"]).json()
    assert body["page"] is None and body["lines"][3]["text"] == "Date of visit: 11/24/2026"
    assert_error(_text(api, case_id, doc["id"], 1), 404, "page_out_of_range")


def test_page_rules(api, ocr_cache):
    case_id = api.new_case()
    doc = _doc_by_original(api, case_id, "referral_order.pdf")
    assert_error(_text(api, case_id, doc["id"]), 422, "page_required")
    assert_error(_text(api, case_id, doc["id"], 99), 404, "page_out_of_range")
    assert_error(_text(api, case_id, doc["id"], 0), 422, "invalid_request")


def test_lines_are_read_once_then_come_from_the_database(api, ocr_cache, monkeypatch):
    case_id = api.new_case()
    doc = _doc_by_original(api, case_id, "therapy_record.pdf")
    reads: list[str] = []
    real = tool_mod.read_numbered

    def counting(path):
        reads.append(path.name)
        return real(path)

    monkeypatch.setattr(documents_service, "read_numbered", counting)
    first = _text(api, case_id, doc["id"], 1).json()
    # Even with the file gone, the cached lines are served without reading it.
    (api.storage.cases_dir / case_id / "documents" / doc["name"]).unlink()
    second = _text(api, case_id, doc["id"], 1).json()
    assert reads == [doc["name"]] and first == second
    assert api.db.get_document_text(doc["id"])["page_count"] == first["page_count"]


def test_text_is_scoped_to_its_case_and_needs_the_key(api, ocr_cache):
    a, b = api.new_case(), api.new_case()
    doc_id = _doc_by_original(api, a, "referral_order.pdf")["id"]
    assert_error(_text(api, b, doc_id, 1), 404, "document_not_found")
    assert_error(_text(api, a, 99999, 1), 404, "document_not_found")
    assert_error(api.get("/cases/case_404/documents/1/text?page=1"), 404, "case_not_found")
    r = api.get(f"/cases/{a}/documents/{doc_id}/text?page=1", key=None)
    assert r.status_code == 401


def _squash(text: str) -> str:  # the renderer's quotes keep runs of spaces pdfplumber joins
    return " ".join(text.split())


def test_every_case_001_citation_points_at_its_quote(api, ocr_cache):
    """The viewer's line for each citation intake makes for case_001 holds the cited text."""
    case_id = api.new_case()
    sources = json.loads((CASE_001 / "sources.json").read_text("utf-8"))
    checked = 0
    for refs in sources.values():
        for ref in refs:
            if ref["file"].endswith(".png") and not tesseract_available():
                continue
            doc = _doc_by_original(api, case_id, ref["file"])
            r = _text(api, case_id, doc["id"], ref.get("page"))
            assert r.status_code == 200, (ref["file"], r.text)
            line = next(ln for ln in r.json()["lines"] if ln["number"] == ref["line"])
            assert _squash(ref["quote"]) in _squash(line["text"]), (ref["file"], ref["line"])
            checked += 1
    assert checked >= 30


def test_the_trace_shows_counts_never_text():
    page = documents_service.PageText(
        7, "a1.pdf", 1, 2, [{"number": 1, "text": "Member: Jane Roe", "ocr": False}], True
    )
    out = documents_service._trace_out(page)
    assert out == {"page": 1, "page_count": 2, "lines": 1, "from_cache": True}
    assert "Jane" not in repr(out)
