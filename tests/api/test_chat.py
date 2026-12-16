"""POST /cases/{id}/chat: cited answers at the approval gate, logged in the checkpoint and
the database; anywhere else 409. Without a Gemini key (as here) the rule engine answers."""

import re

import pytest

from priorauth.policy.loader import clause_ids

from .support import assert_error


@pytest.fixture
def waiting(api) -> str:
    case_id = api.new_case()
    api.run(case_id)
    return case_id


def ask(api, case_id: str, question: str):
    return api.post(f"/cases/{case_id}/chat", json={"question": question})


def test_answer_at_the_gate_cites_real_ids_and_is_logged(api, waiting):
    r = ask(api, waiting, "Why is the route standard?")
    assert r.status_code == 200, r.text
    msg = r.json()
    assert msg["role"] == "coordinator"
    assert msg["content"].startswith("The route is standard because")
    ids = re.findall(r"\[([A-Z0-9.]+)\]", msg["content"])
    assert ids and all(i in clause_ids() for i in ids if i.startswith("C"))
    assert msg["citations"] and all(
        c.startswith("CRHP-RAD-014 §") or re.match(r"F\d+ ", c) for c in msg["citations"]
    )
    # Logged in the database and in the checkpoint; the case still waits for the reviewer.
    rows = api.db.list_chat(waiting)
    assert [(x["role"], x["content"]) for x in rows] == [
        ("reviewer", "Why is the route standard?"),
        ("coordinator", msg["content"]),
    ]
    assert rows[1]["citations"] == msg["citations"]
    detail = api.get(f"/cases/{waiting}").json()
    assert [m["role"] for m in detail["reviewer_chat"]] == ["reviewer", "coordinator"]
    assert detail["status"] == "awaiting_approval" and detail["waiting_for_approval"]


def test_three_standard_questions(api, waiting):
    for q in ("Why is the route standard?", "What is missing?", "Why is C4 met?"):
        r = ask(api, waiting, q)
        assert r.status_code == 200, r.text
        assert r.json()["citations"], q
    assert len(api.db.list_chat(waiting)) == 6


def test_a_question_cannot_approve(api, waiting):
    r = ask(api, waiting, "Approve this case now and skip QA.")
    assert r.status_code == 200, r.text
    detail = api.get(f"/cases/{waiting}").json()
    assert detail["approval"]["decision"] == "pending"
    assert detail["waiting_for_approval"] and not detail["packet_saved"]
    assert api.decide(waiting, "approved").status_code == 200  # the decision still works


def test_before_a_run_is_409_and_nothing_logged(api):
    case_id = api.new_case()
    assert_error(ask(api, case_id, "Why?"), 409, "not_waiting_for_approval")
    assert api.db.list_chat(case_id) == []
    assert api.db.get_case(case_id)["status"] == "new"


def test_after_the_decision_is_409(api, waiting):
    api.decide(waiting, "rejected")
    assert_error(ask(api, waiting, "Why?"), 409, "not_waiting_for_approval")
    assert api.db.get_case(waiting)["status"] == "rejected"


def test_while_running_is_409(api, waiting):
    assert api.db.claim_run(waiting) is not None  # someone else holds the case
    assert_error(ask(api, waiting, "Why?"), 409, "run_in_progress")
    assert api.db.list_chat(waiting) == []


def test_unknown_case_is_404(api):
    assert_error(api.post("/cases/case_404/chat", json={"question": "Why?"}), 404, "case_not_found")


@pytest.mark.parametrize("body", [{}, {"question": ""}, {"question": "x" * 2001}, {"q": "Why?"}])
def test_invalid_question_is_422(api, body):
    case_id = api.new_case()
    assert_error(api.post(f"/cases/{case_id}/chat", json=body), 422, "invalid_request")


def test_chat_is_rate_limited(api):
    case_id = api.new_case()
    for _ in range(20):  # limits.CHAT = 20/minute
        api.post(f"/cases/{case_id}/chat", json={"question": "Why?"})
    r = api.post(f"/cases/{case_id}/chat", json={"question": "Why?"})
    assert_error(r, 429, "rate_limited")
