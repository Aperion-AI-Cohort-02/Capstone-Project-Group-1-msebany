"""GET /cases/{id}/packet and /packet.pdf: 404 until approved; the PDF is P-35 (501)."""

from .support import assert_error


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


def test_packet_pdf_is_404_until_approved_then_501(api):
    case_id = api.new_case()
    api.run(case_id)
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 404, "packet_not_found")
    api.decide(case_id, "approved")
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 501, "not_implemented")


def test_rejected_case_has_no_packet(api):
    case_id = api.new_case()
    api.run(case_id)
    api.decide(case_id, "rejected")
    assert_error(api.get(f"/cases/{case_id}/packet"), 404, "packet_not_found")
    assert_error(api.get(f"/cases/{case_id}/packet.pdf"), 404, "packet_not_found")


def test_unknown_case_is_404(api):
    assert_error(api.get("/cases/case_404/packet"), 404, "case_not_found")
    assert_error(api.get("/cases/case_404/packet.pdf"), 404, "case_not_found")
