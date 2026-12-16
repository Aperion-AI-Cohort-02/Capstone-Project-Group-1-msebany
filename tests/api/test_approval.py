"""POST /cases/{id}/approval: only "approved" saves a packet; the reviewer is the X-Reviewer
header (the login), never the body."""

import json

import pytest

from priorauth.api.routes import approval as approval_route

from .support import REVIEWER, assert_error

SAVED = {"letter.txt", "packet.json", "readiness.json", "approval.json"}


@pytest.fixture
def waiting(api) -> str:
    case_id = api.new_case()
    api.run(case_id)
    return case_id


def packet_files(api, case_id) -> set[str]:
    folder = api.storage.packet_dir(case_id)
    return {p.name for p in folder.iterdir()} if folder.exists() else set()


def test_approve_saves_a_packet(api, waiting):
    r = api.decide(waiting, "approved", note="  looks complete ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "saved" and body["packet_saved"] is True
    assert body["approval"]["decision"] == "approved"
    assert body["approval"]["reviewer"] == REVIEWER  # from the header
    assert body["approval"]["note"] == "looks complete"
    assert not body["waiting_for_approval"]
    # Files in storage, packet and approval rows in the database.
    assert packet_files(api, waiting) == SAVED
    saved = json.loads(api.storage.get_packet_file(waiting, "approval.json"))
    assert saved["decision"] == "approved" and saved["reviewer"] == REVIEWER
    assert api.db.get_packet(waiting)["route"] == body["readiness"]["route"]
    assert [a["decision"] for a in api.db.list_approvals(waiting)] == ["approved"]
    assert api.get(f"/cases/{waiting}/packet").status_code == 200


@pytest.mark.parametrize("decision", ["rejected", "changes_requested"])
def test_reject_saves_nothing(api, waiting, decision):
    r = api.decide(waiting, decision, note="missing imaging")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == decision and body["packet_saved"] is False
    assert body["approval"]["decision"] == decision
    assert packet_files(api, waiting) == set()
    assert not (api.tmp_path / "runs").exists()
    assert api.db.get_packet(waiting) is None and api.db.list_approvals(waiting) == []
    assert_error(api.get(f"/cases/{waiting}/packet"), 404, "packet_not_found")


def test_the_reviewer_header_is_required(api, waiting):
    r = api.post(f"/cases/{waiting}/approval", json={"decision": "approved"})
    assert_error(r, 422, "reviewer_required")
    r = api.post(f"/cases/{waiting}/approval", json={"decision": "approved"}, reviewer="  ")
    assert_error(r, 422, "reviewer_required")
    assert packet_files(api, waiting) == set()
    assert api.db.get_case(waiting)["status"] == "awaiting_approval"


@pytest.mark.parametrize(
    "body",
    [
        {"decision": "approved", "reviewer": "Mallory"},  # the reviewer never comes from the body
        {"decision": "pending"},
        {"decision": "submit_to_payer"},
        {},
        {"decision": "approved", "note": "x" * 2001},
    ],
)
def test_invalid_bodies_are_422_and_save_nothing(api, waiting, body):
    r = api.post(f"/cases/{waiting}/approval", json=body, reviewer=REVIEWER)
    assert_error(r, 422, "invalid_request")
    assert packet_files(api, waiting) == set()
    assert api.db.get_case(waiting)["status"] == "awaiting_approval"


def test_unknown_case_is_404(api):
    assert_error(api.decide("case_404", "approved"), 404, "case_not_found")


def test_not_waiting_is_409_and_keeps_the_status(api):
    case_id = api.new_case()  # never run
    assert_error(api.decide(case_id, "approved"), 409, "not_waiting_for_approval")
    assert api.db.get_case(case_id)["status"] == "new"
    assert packet_files(api, case_id) == set()


def test_deciding_twice_is_409(api, waiting):
    assert api.decide(waiting, "rejected").status_code == 200
    assert_error(api.decide(waiting, "approved"), 409, "not_waiting_for_approval")
    assert packet_files(api, waiting) == set()
    assert api.db.get_case(waiting)["status"] == "rejected"


def test_a_decision_during_a_run_is_409(api, waiting):
    api.db.claim_run(waiting)
    assert_error(api.decide(waiting, "approved"), 409, "run_in_progress")
    assert packet_files(api, waiting) == set()


def test_traces_are_flushed(api, waiting, monkeypatch):
    flushed = []
    monkeypatch.setattr(approval_route, "flush_traces", lambda: flushed.append(1))
    api.decide(waiting, "approved")
    assert flushed == [1]
    api.decide(waiting, "approved")  # 409: flushed anyway
    assert flushed == [1, 1]


def test_approvals_are_rate_limited(api, waiting):
    for _ in range(30):  # limits.APPROVAL = 30/minute
        api.decide(waiting, "rejected")
    assert_error(api.decide(waiting, "rejected"), 429, "rate_limited")
