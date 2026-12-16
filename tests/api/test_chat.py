"""POST /cases/{id}/chat: a stub (501) until P-25, after the usual checks."""

import pytest

from .support import assert_error


def test_chat_is_not_implemented_yet(api):
    case_id = api.new_case()
    r = api.post(f"/cases/{case_id}/chat", json={"question": "Why is the route standard?"})
    assert_error(r, 501, "not_implemented")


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
