"""Email senders: every mode, offline only (Resend through httpx.MockTransport).

No __init__.py in this folder on purpose: with one, pytest would import it as a top-level
package named "email" and hide the standard library's email module.
"""

import io
import json
import logging

import pytest

pytest.importorskip("httpx")
pytest.importorskip("pydantic_settings")

import httpx

from priorauth.config import Settings
from priorauth.email import (
    ConsoleSender,
    EmailConfigError,
    OffSender,
    OutboxSender,
    ResendSender,
    get_email_sender,
)
from priorauth.email import senders as senders_module

TO = "carla@example.org"
LINK = "https://app.example.org/invite#t=SECRET-TOKEN-123"
SUBJECT = "You are invited to PriorAuth Intelligence"
TEXT = f"Hello Carla,\n\nSet your password here:\n{LINK}\n"
HTML = f'<p>Hello Carla,</p><p><a href="{LINK}">{LINK}</a></p>'
KEY = "re_test_key_abc"
FROM = "PriorAuth Intelligence <no-reply@example.org>"


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _resend(handler) -> ResendSender:
    return ResendSender(KEY, FROM, client=_client(handler))


def _ok(seen: list | None = None, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json={"id": "49a3999c-0ce1-4ea6-ab68-afcd6dc2e794"})

    return handler


def _no_call(request: httpx.Request) -> httpx.Response:
    raise AssertionError("no HTTP call expected")


# --- off -------------------------------------------------------------------------------


def test_off_sends_nothing():
    assert OffSender().send(TO, SUBJECT, TEXT, HTML) is False


def test_off_is_the_default_outside_local():
    assert isinstance(get_email_sender(_settings(env="production")), OffSender)


# --- console ---------------------------------------------------------------------------


def test_console_prints_the_whole_email():
    out = io.StringIO()
    assert ConsoleSender("local", stream=out).send(TO, SUBJECT, TEXT, HTML) is True
    printed = out.getvalue()
    assert TO in printed and SUBJECT in printed and LINK in printed


def test_console_prints_to_stdout_by_default(capsys):
    assert ConsoleSender("local").send(TO, SUBJECT, TEXT, HTML) is True
    assert LINK in capsys.readouterr().out


@pytest.mark.parametrize("env", ["production", "preview", "ci", "Local", ""])
def test_console_refused_outside_local(env):
    with pytest.raises(EmailConfigError):
        ConsoleSender(env)


def test_console_is_the_local_default_and_refused_when_forced_elsewhere():
    assert isinstance(get_email_sender(_settings(env="local")), ConsoleSender)
    with pytest.raises(EmailConfigError):
        get_email_sender(_settings(env="production", email_mode="console"))


# --- outbox ----------------------------------------------------------------------------


def test_outbox_writes_one_json_file(tmp_path):
    sender = get_email_sender(_settings(env="ci", email_mode="outbox", cache_dir=tmp_path))
    assert isinstance(sender, OutboxSender)
    assert sender.send(TO, SUBJECT, TEXT, HTML) is True
    (path,) = (tmp_path / "outbox").glob("*.json")
    assert path.name.endswith(".json") and "Z-" in path.name
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "to": TO,
        "subject": SUBJECT,
        "text": TEXT,
        "html": HTML,
    }


def test_outbox_names_are_unique_and_start_with_utc_time(tmp_path):
    sender = OutboxSender(tmp_path)
    for i in range(5):  # same microsecond is possible: the random part keeps names apart
        assert sender.send(TO, f"{SUBJECT} {i}", TEXT, HTML)
    paths = list((tmp_path / "outbox").glob("*.json"))
    assert len(paths) == 5
    assert all(p.name[:8].isdigit() and p.name[8] == "T" for p in paths)
    subjects = {json.loads(p.read_text(encoding="utf-8"))["subject"] for p in paths}
    assert subjects == {f"{SUBJECT} {i}" for i in range(5)}


def test_outbox_write_failure_returns_false(tmp_path):
    blocker = tmp_path / "outbox"
    blocker.write_text("a file where the folder should be", encoding="utf-8")
    assert OutboxSender(tmp_path).send(TO, SUBJECT, TEXT, HTML) is False


# --- resend ----------------------------------------------------------------------------


def test_resend_request_shape():
    seen: list[httpx.Request] = []
    assert _resend(_ok(seen)).send(TO, SUBJECT, TEXT, HTML) is True
    (request,) = seen
    assert request.method == "POST"
    assert str(request.url) == "https://api.resend.com/emails"
    assert request.headers["Authorization"] == f"Bearer {KEY}"
    assert request.headers["User-Agent"] == senders_module.USER_AGENT
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Idempotency-Key"]
    body = json.loads(request.content)
    assert body == {"from": FROM, "to": [TO], "subject": SUBJECT, "text": TEXT, "html": HTML}
    assert KEY not in request.content.decode()  # the key only in the header
    assert KEY not in str(request.url)


def test_resend_new_idempotency_key_per_email():
    seen: list[httpx.Request] = []
    sender = _resend(_ok(seen))
    sender.send(TO, SUBJECT, TEXT, HTML)
    sender.send(TO, SUBJECT, TEXT, HTML)
    assert seen[0].headers["Idempotency-Key"] != seen[1].headers["Idempotency-Key"]


@pytest.mark.parametrize("status", [400, 401, 403, 422, 429, 500, 503])
def test_resend_error_status_returns_false(status):
    assert _resend(_ok(status=status)).send(TO, SUBJECT, TEXT, HTML) is False


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_resend_network_error_returns_false(error):
    def handler(request: httpx.Request) -> httpx.Response:
        raise error(f"failed for {TO} {LINK}", request=request)

    assert _resend(handler).send(TO, SUBJECT, TEXT, HTML) is False


@pytest.mark.parametrize(("key", "sender"), [(None, FROM), ("", FROM), (KEY, None), (KEY, " ")])
def test_resend_needs_key_and_sender(key, sender):
    with pytest.raises(EmailConfigError):
        ResendSender(key, sender, client=_client(_no_call))


def test_resend_key_never_in_config_error():
    with pytest.raises(EmailConfigError) as e:
        ResendSender(KEY, None)
    assert KEY not in str(e.value)


def test_get_email_sender_resend_and_offline_guard():
    online = _settings(
        env="production", email_mode="resend", resend_api_key=KEY, email_from=FROM, offline=False
    )
    assert isinstance(get_email_sender(online), ResendSender)
    offline = _settings(
        env="production", email_mode="resend", resend_api_key=KEY, email_from=FROM, offline=True
    )
    assert isinstance(get_email_sender(offline), OffSender)
    with pytest.raises(EmailConfigError):  # a missing key fails even offline
        get_email_sender(_settings(env="production", email_mode="resend", offline=True))


# --- nothing private in logs -------------------------------------------------------------


def _resend_raises(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"failed for {TO} {LINK}", request=request)


@pytest.mark.parametrize(
    "make",
    [
        lambda tmp: OffSender(),
        lambda tmp: OutboxSender(tmp),
        lambda tmp: OutboxSender(tmp / "blocked"),  # write fails
        lambda tmp: _resend(_ok()),
        lambda tmp: _resend(_ok(status=500)),
        lambda tmp: _resend(_resend_raises),
    ],
    ids=["off", "outbox", "outbox-failure", "resend", "resend-500", "resend-network"],
)
def test_no_sender_logs_address_link_or_body(make, tmp_path, caplog, capsys):
    (tmp_path / "blocked").mkdir()
    (tmp_path / "blocked" / "outbox").write_text("not a folder", encoding="utf-8")
    caplog.set_level(logging.DEBUG)
    make(tmp_path).send(TO, SUBJECT, TEXT, HTML)
    logged = caplog.text + "".join(str(r.args) for r in caplog.records)
    for secret in (TO, LINK, "SECRET-TOKEN-123", KEY, "Hello Carla"):
        assert secret not in logged
    out = capsys.readouterr()
    assert LINK not in out.out and LINK not in out.err
