"""GET /cases/{id}/packet and /packet.pdf: 404 until approved, then the packet (P-35)."""

import io

import pytest

from priorauth.agents.packet_pdf import DISCLAIMER

from .support import REVIEWER, assert_error


def pdf_pages(data: bytes) -> list[str]:
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(io.BytesIO(data))
    return [" ".join((pg.extract_text() or "").split()) for pg in reader.pages]


def test_packet_is_404_until_approved_then_json(api):
    case_id = api.new_case()
    assert_error(api.get(f"/cases/{case_id}/packet"), 404, "packet_not_found")
    api.run(case_id)
    assert_error(api.get(f"/cases/{case_id}/packet"), 404, "packet_not_found")  # at the gate
    assert api.decide(case_id, "approved").status_code == 200
    r = api.get(f"/cases/{case_id}/packet")
    assert r.status_code == 200
    body = r.json()
    assert body["case_id"] == case_id and body["packet"]["letter_text"]
    assert body["route"] == body["packet"]["route"] == body["readiness"]["route"]
    assert body["saved_at"]


def test_packet_pdf_is_404_until_approved_then_valid_pdf(api):
    pytest.importorskip("reportlab")
    case_id = api.new_case()
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 404, "packet_not_found")  # no run
    api.run(case_id)
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 404, "packet_not_found")  # at the gate
    assert api.decide(case_id, "approved", note="Complete.").status_code == 200
    r = api.get(f"/cases/{case_id}/packet.pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == f'attachment; filename="packet-{case_id}.pdf"'
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in r.headers["cache-control"]
    assert r.content == api.storage.get_packet_file(case_id, "packet.pdf")  # the stored copy
    pages = pdf_pages(r.content)
    assert pages and all(DISCLAIMER in text for text in pages)
    text = " ".join(pages)
    assert REVIEWER in text and "Complete." in text and "Readiness checklist" in text


def test_packet_pdf_without_a_stored_copy_is_rendered_not_written(api):
    """A packet approved before packet.pdf existed: served from the database rows."""
    pytest.importorskip("reportlab")
    case_id = api.new_case()
    api.run(case_id)
    api.decide(case_id, "approved")
    stored = api.tmp_path / "runs" / case_id / "packet.pdf"
    stored.unlink()
    r = api.get(f"/cases/{case_id}/packet.pdf")
    assert r.status_code == 200
    pages = pdf_pages(r.content)
    assert all(DISCLAIMER in text for text in pages) and REVIEWER in " ".join(pages)
    assert not stored.exists()


def test_rejected_case_has_no_packet(api):
    case_id = api.new_case()
    api.run(case_id)
    api.decide(case_id, "rejected")
    assert_error(api.get(f"/cases/{case_id}/packet"), 404, "packet_not_found")
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 404, "packet_not_found")


def test_unknown_case_is_404(api):
    assert_error(api.get("/cases/case_404/packet"), 404, "case_not_found")
    assert_error(api.get("/cases/case_404/packet.pdf"), 404, "case_not_found")
