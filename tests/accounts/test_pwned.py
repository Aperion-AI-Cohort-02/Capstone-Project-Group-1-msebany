"""Have I Been Pwned range check, always with a mocked HTTP transport (never the network)."""

import hashlib
import logging

import pytest

pytest.importorskip("httpx")
pytest.importorskip("pydantic_settings")

import httpx

from priorauth.accounts import pwned
from priorauth.accounts.pwned import check_pwned
from priorauth.config import Settings

PASSWORD = "correct horse battery staple"
SHA1 = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
PREFIX, SUFFIX = SHA1[:5], SHA1[5:]


def _online(**kw) -> Settings:
    return Settings(_env_file=None, offline=False, pwned_passwords="on", **kw)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _answer(body: str, seen: list | None = None, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, text=body)

    return handler


def _no_call(request: httpx.Request) -> httpx.Response:
    raise AssertionError("pwned check must not make an HTTP call here")


def test_breached_sends_only_the_prefix_with_padding():
    seen: list[httpx.Request] = []
    body = "\r\n".join(
        [
            "0018A45C4D1DEF81644B54AB7F969B88D65:0",
            f"{SUFFIX}:42",
            "FFFFF000000000000000000000000000AB:3",
        ]
    )
    assert (
        check_pwned(PASSWORD, settings=_online(), client=_client(_answer(body, seen))) == "breached"
    )
    (request,) = seen
    assert str(request.url) == f"https://api.pwnedpasswords.com/range/{PREFIX}"
    assert SUFFIX not in str(request.url) and PASSWORD not in str(request.url)
    assert request.content == b""  # nothing in the body either
    assert request.headers["Add-Padding"] == "true"
    assert request.headers["User-Agent"] == pwned.USER_AGENT
    assert request.extensions["timeout"]["read"] == pwned.TIMEOUT_SECONDS


def test_lower_case_suffix_in_the_answer_still_matches():
    body = f"{SUFFIX.lower()}:7"
    assert check_pwned(PASSWORD, settings=_online(), client=_client(_answer(body))) == "breached"


@pytest.mark.parametrize(
    "body",
    [
        "0018A45C4D1DEF81644B54AB7F969B88D65:1",  # other suffixes only
        f"{SUFFIX}:0",  # a padding entry for our suffix: count 0 means not breached
        f"{SUFFIX}:x",  # a malformed count is not a hit
        "",
    ],
)
def test_clean_answers(body):
    assert check_pwned(PASSWORD, settings=_online(), client=_client(_answer(body))) == "clean"


@pytest.mark.parametrize(
    "settings",
    [
        Settings(_env_file=None, offline=True, pwned_passwords="on"),
        Settings(_env_file=None, offline=False, pwned_passwords="off"),
    ],
    ids=["offline", "pwned-off"],
)
def test_off_makes_no_http_call(settings):
    assert check_pwned(PASSWORD, settings=settings, client=_client(_no_call)) == "off"


def test_reads_settings_itself_and_conftest_keeps_it_offline(monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: pytest.fail("network call"))
    assert check_pwned(PASSWORD) == "off"  # conftest sets PRIORAUTH_OFFLINE=1


def _raise(exc: Exception):
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        (_raise(httpx.ReadTimeout("slow")), "ReadTimeout"),
        (_raise(httpx.ConnectError("down")), "ConnectError"),
        (_answer("busy", status=503), "HTTPStatusError"),
    ],
)
def test_failures_return_unknown_and_log_only_the_type(caplog, handler, kind):
    caplog.set_level(logging.DEBUG, logger="priorauth.accounts.pwned")
    assert check_pwned(PASSWORD, settings=_online(), client=_client(handler)) == "unknown"
    assert kind in caplog.text
    for secret in (PASSWORD, SHA1, PREFIX, SUFFIX):
        assert secret not in caplog.text


def test_builds_and_closes_its_own_client_when_none_is_given(monkeypatch):
    made: list[httpx.Client] = []
    real_client = httpx.Client

    def factory(*args, **kwargs):
        assert kwargs.get("timeout") == pwned.TIMEOUT_SECONDS
        client = real_client(transport=httpx.MockTransport(_answer(f"{SUFFIX}:1")))
        made.append(client)
        return client

    monkeypatch.setattr(httpx, "Client", factory)
    assert check_pwned(PASSWORD, settings=_online()) == "breached"
    assert len(made) == 1 and made[0].is_closed


def test_a_given_client_is_left_open():
    client = _client(_answer(""))
    check_pwned(PASSWORD, settings=_online(), client=client)
    assert not client.is_closed
    client.close()
