"""POST /cases/{id}/feedback: "user_feedback" on the case's latest run; never breaks."""

import pytest

from priorauth.api.routes import feedback as feedback_route

from .support import assert_error


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def fake_send(run_id, key, score, comment=None, project_name=None):
        calls.append((run_id, key, score, comment))
        return True

    monkeypatch.setattr(feedback_route, "send_feedback", fake_send)
    return calls


def test_feedback_goes_to_the_latest_run(api, sent):
    case_id = api.new_case()
    run_id = api.run(case_id)[0][1]["run_id"]
    r = api.post(f"/cases/{case_id}/feedback", json={"score": 1, "comment": "clear letter"})
    assert r.status_code == 204 and r.content == b""
    assert sent == [(run_id, "user_feedback", 1.0, "clear letter")]


def test_feedback_when_langsmith_is_off_is_still_204(api):
    case_id = api.new_case()
    api.run(case_id)  # tracing is off in tests: the real send_feedback returns False
    r = api.post(f"/cases/{case_id}/feedback", json={"score": 0})
    assert r.status_code == 204


def test_feedback_before_any_run_is_409(api, sent):
    case_id = api.new_case()
    assert_error(api.post(f"/cases/{case_id}/feedback", json={"score": 1}), 409, "no_run")
    assert sent == []


@pytest.mark.parametrize(
    "body", [{"score": 2}, {}, {"score": 1, "comment": "x" * 2001}, {"score": 1, "extra": 1}]
)
def test_invalid_feedback_is_422(api, sent, body):
    case_id = api.new_case()
    api.run(case_id)
    assert_error(api.post(f"/cases/{case_id}/feedback", json=body), 422, "invalid_request")
    assert sent == []


def test_unknown_case_is_404(api, sent):
    assert_error(api.post("/cases/case_404/feedback", json={"score": 1}), 404, "case_not_found")


def test_traces_are_flushed(api, sent, monkeypatch):
    flushed = []
    monkeypatch.setattr(feedback_route, "flush_traces", lambda: flushed.append(1))
    case_id = api.new_case()
    api.run(case_id)
    api.post(f"/cases/{case_id}/feedback", json={"score": 1})
    assert flushed == [1]


def test_feedback_is_rate_limited(api, sent):
    case_id = api.new_case()
    api.run(case_id)
    for _ in range(30):  # limits.FEEDBACK = 30/minute
        assert api.post(f"/cases/{case_id}/feedback", json={"score": 1}).status_code == 204
    assert_error(api.post(f"/cases/{case_id}/feedback", json={"score": 1}), 429, "rate_limited")
