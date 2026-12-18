"""GET /cases (dashboard list) and GET /cases/{id} (CaseDetail)."""

from priorauth.api.models import document_infos
from priorauth.schemas import CaseDocument, DocumentType

from .support import CASE_001, assert_error, make_api


def test_list_cases_empty(api):
    r = api.get("/cases")
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "page": 1, "page_size": 20}


def test_list_shows_status_route_and_risk(api):
    fresh, done = api.new_case(), api.new_case()
    api.run(done)
    items = {c["case_id"]: c for c in api.get("/cases").json()["items"]}
    assert items[fresh]["status"] == "new" and items[fresh]["route"] is None
    assert items[done]["status"] == "awaiting_approval"
    detail = api.get(f"/cases/{done}").json()
    assert items[done]["route"] == detail["readiness"]["route"]


def test_list_filters_and_pages(api):
    a, b = api.new_case(), api.new_case()
    api.run(a)
    r = api.get("/cases", params={"status": "awaiting_approval"}).json()
    assert [c["case_id"] for c in r["items"]] == [a] and r["total"] == 1
    r = api.get("/cases", params={"q": b[-6:]}).json()
    assert [c["case_id"] for c in r["items"]] == [b]
    assert api.get("/cases", params={"page": 2}).json()["items"] == []


def test_list_rejects_bad_query(api):
    assert_error(api.get("/cases", params={"page": 0}), 422, "invalid_request")
    assert_error(api.get("/cases", params={"q": "x" * 65}), 422, "invalid_request")


def test_detail_before_a_run(api):
    case_id = api.new_case()
    r = api.get(f"/cases/{case_id}")
    assert r.status_code == 200
    body = r.json()
    assert body["case_id"] == case_id and body["status"] == "new"
    assert body["facts"] == [] and body["readiness"] is None and body["packet"] is None
    assert body["approval"]["decision"] == "pending"
    assert not body["waiting_for_approval"] and body["run_id"] is None
    originals = sorted(p.name for p in (CASE_001 / "documents").iterdir())
    assert sorted(d["original_name"] for d in body["documents"]) == originals


def test_detail_at_the_gate_never_sends_document_text(api):
    case_id = api.new_case()
    api.run(case_id)
    body = api.get(f"/cases/{case_id}").json()
    assert body["waiting_for_approval"] and body["current_step"] == "await_approval"
    assert body["facts"] and body["readiness"]["criteria"] and body["packet"]["letter_text"]
    assert [s["seq"] for s in body["steps"]] == list(range(1, len(body["steps"]) + 1))
    assert body["run_id"] and body["trace_url"] is None  # tracing is off in tests
    for doc in body["documents"]:
        assert "text" not in doc


def test_document_infos_join_intake_by_stored_name_without_text():
    rows = [
        {
            "id": 1,
            "name": "a1.pdf",
            "original_name": "referral.pdf",
            "content_type": "application/pdf",
            "size": 3,
        },
        {"id": 2, "name": "b2.png", "original_name": None, "content_type": "image/png", "size": 4},
    ]
    docs = [
        CaseDocument(
            file="a1.pdf", doc_type=DocumentType.REFERRAL_ORDER, page_count=2, text="SECRET"
        )
    ]
    infos = document_infos(rows, docs)
    assert infos[0].doc_type == "referral_order" and infos[0].page_count == 2
    assert infos[1].doc_type is None
    assert "SECRET" not in str([i.model_dump() for i in infos])


def test_unknown_case_is_404(api):
    assert_error(api.get("/cases/case_404"), 404, "case_not_found")
    assert_error(api.get("/cases/..%2Fx"), 404, "not_found")


def test_detail_marks_a_deleted_approver_account_closed(tmp_path):
    api = make_api(tmp_path, auth_source="backend")
    case_id = api.new_case()
    assert api.post(f"/cases/{case_id}/runs", role="reviewer").status_code == 200
    r = api.post(f"/cases/{case_id}/approval", role="reviewer", json={"decision": "approved"})
    assert r.status_code == 200, r.text
    body = api.get(f"/cases/{case_id}", role="admin").json()
    assert body["approval"]["reviewer"] == "reviewer1"
    assert body["reviewer_account_closed"] is False

    reviewer_id = api.users["reviewer"]["id"]
    r = api.post(
        f"/admin/users/{reviewer_id}/delete",
        role="admin",
        json={"confirm_username": "reviewer1"},
    )
    assert r.status_code == 200, r.text
    body = api.get(f"/cases/{case_id}", role="admin").json()
    assert body["approval"]["reviewer"] == "reviewer1"  # the name stays on record
    assert body["reviewer_account_closed"] is True


def test_detail_without_an_account_is_not_closed(api):
    case_id = api.new_case()
    api.run(case_id)
    assert api.decide(case_id, "approved").status_code == 200
    assert api.get(f"/cases/{case_id}").json()["reviewer_account_closed"] is False
