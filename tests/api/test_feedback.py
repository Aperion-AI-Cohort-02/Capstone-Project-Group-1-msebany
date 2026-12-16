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


def test_a_sender_that_raises_never_breaks_the_request(api, monkeypatch):
    def broken(*a, **kw):
        raise RuntimeError("LangSmith is down")

    monkeypatch.setattr(feedback_route, "send_feedback", broken)
    case_id = api.new_case()
    api.run(case_id)
    assert api.post(f"/cases/{case_id}/feedback", json={"score": 1}).status_code == 204


def test_a_correction_is_sent_after_the_thumbs(api, sent):
    case_id = api.new_case()
    run_id = api.run(case_id)[0][1]["run_id"]
    body = {"score": 0, "comment": "wrong dates", "correction": "  PT from 2026-09-01  "}
    assert api.post(f"/cases/{case_id}/feedback", json=body).status_code == 204
    assert sent == [
        (run_id, "user_feedback", 0.0, "wrong dates"),
        (run_id, "correction", 0.0, "PT from 2026-09-01"),
    ]


@pytest.mark.parametrize("correction", [None, "", "   "])
def test_a_blank_correction_is_not_sent(api, sent, correction):
    case_id = api.new_case()
    api.run(case_id)
    body = {"score": 1, "correction": correction}
    assert api.post(f"/cases/{case_id}/feedback", json=body).status_code == 204
    assert [key for _, key, _, _ in sent] == ["user_feedback"]


def test_a_too_long_correction_is_422(api, sent):
    case_id = api.new_case()
    api.run(case_id)
    body = {"score": 0, "correction": "x" * 2001}
    assert_error(api.post(f"/cases/{case_id}/feedback", json=body), 422, "invalid_request")
    assert sent == []


class _Project:
    id = "project-1"
    url = "https://smith.example/o/t/projects/p/project-1"


def _langsmith_on(monkeypatch, client):
    """Tracing on, with a fake LangSmith client: nothing leaves the process."""
    from priorauth import tracing

    monkeypatch.setattr(tracing, "tracing_on", lambda: True)
    monkeypatch.setattr(tracing, "masking_client", lambda: client)
    monkeypatch.setattr(tracing, "_project", lambda name: _Project())
    monkeypatch.setattr(feedback_route, "flush_traces", lambda: None)  # not a real client


def test_the_langsmith_client_gets_thumbs_and_correction(api, monkeypatch):
    sent = []

    class Client:
        def create_feedback(self, **kw):
            sent.append(kw)

    case_id = api.new_case()
    run_id = api.run(case_id)[0][1]["run_id"]
    _langsmith_on(monkeypatch, Client())
    body = {"score": 0, "comment": "wrong dates", "correction": "PT from 2026-09-01"}
    assert api.post(f"/cases/{case_id}/feedback", json=body).status_code == 204
    common = {"run_id": run_id, "trace_id": run_id, "session_id": _Project.id}
    assert sent == [
        {**common, "key": "user_feedback", "score": 0.0, "comment": "wrong dates"},
        {**common, "key": "correction", "score": 0.0, "comment": "PT from 2026-09-01"},
    ]


def test_a_failing_langsmith_client_never_breaks_feedback(api, monkeypatch):
    class Client:
        def create_feedback(self, **kw):
            raise ConnectionError("LangSmith is down")

    case_id = api.new_case()
    api.run(case_id)
    _langsmith_on(monkeypatch, Client())
    body = {"score": 0, "correction": "PT from 2026-09-01"}
    assert api.post(f"/cases/{case_id}/feedback", json=body).status_code == 204
