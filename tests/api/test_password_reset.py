"""POST /internal/auth/password/forgot, /password/reset/check and /password/reset
(Reviewer Accounts Guide ch. 7, ACC-12).

What matters: forgot gives the same answer for every input and emails only an active account
with an address, at most FORGOT_PER_ACCOUNT_PER_HOUR times an hour; a reset link works once,
for 30 minutes, only for an active account; a reset ends every session, clears the lockout and
sends the "password changed" email; no token or password appears in a response, log record or
audit row, and a typed unknown name is never stored.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from priorauth.accounts.passwords import hash_password, verify_password
from priorauth.accounts.tokens import hash_token
from priorauth.api import limits
from priorauth.api.routes import internal_auth
from priorauth.storage.accounts import (
    auth_tokens,
    create_user,
    get_user,
    list_audit_events,
    users,
    utcnow,
)

from .support import KEY, assert_error, make_api

BASE = "https://app.example.org"
FORGOT = "/internal/auth/password/forgot"
CHECK = "/internal/auth/password/reset/check"
RESET = "/internal/auth/password/reset"
OLD_PASSWORD = "copper kettle harbor evening"  # gitleaks:allow (test password)
PASSWORD = "violet tractor sundial meadow"  # gitleaks:allow (test password)
IP = "203.0.113.7"


@pytest.fixture
def api(tmp_path):
    return make_api(tmp_path, auth_source="backend", email_mode="outbox", app_base_url=BASE)


def add_user(api, username: str, status: str = "active", email: str | None = "auto") -> dict:
    with api.db.engine.begin() as conn:
        return create_user(
            conn,
            username=username,
            display_name=f"{username.title()} Person",
            role="reviewer",
            status=status,
            email=f"{username}@example.org" if email == "auto" else email,
            password_hash=hash_password(OLD_PASSWORD) if status != "invited" else None,
        )


def give_email(api, role: str = "reviewer") -> dict:
    """Give a seeded user an email (seeded users have none) and return the fresh row."""
    user_id = api.users[role]["id"]
    with api.db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == user_id)
            .values(email=f"{role}@example.org", password_hash=hash_password(OLD_PASSWORD))
        )
        return get_user(conn, user_id)


def forgot(api, typed: str, ip: str = IP):
    return api.post(FORGOT, json={"username_or_email": typed}, headers={"X-Client-IP": ip})


def check(api, token, ip=IP):
    return api.post(CHECK, json={"token": token}, headers={"X-Client-IP": ip})


def reset(api, token, password=PASSWORD, ip=IP):
    return api.post(RESET, json={"token": token, "password": password}, headers={"X-Client-IP": ip})


def outbox(api) -> list[dict]:
    folder = api.tmp_path / "cache" / "outbox"
    return [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]


def reset_mails(api) -> list[dict]:
    return [m for m in outbox(api) if m["subject"].startswith("Reset your")]


def token_from(mail: dict) -> str:
    return mail["text"].split("#t=", 1)[1].split()[0]


def link_for(api, typed: str) -> str:
    """Ask for a reset link and return the token from the newest reset email."""
    before = len(reset_mails(api))
    assert forgot(api, typed).status_code == 202
    mails = reset_mails(api)
    assert len(mails) == before + 1
    return token_from(mails[-1])


def row(api, user_id):
    with api.db.engine.connect() as conn:
        return get_user(conn, user_id)


def token_row(api, token):
    with api.db.engine.connect() as conn:
        found = conn.execute(
            select(auth_tokens).where(auth_tokens.c.token_hash == hash_token(token))
        ).first()
    return dict(found._mapping) if found else None


def audit(api, action=None):
    with api.db.engine.connect() as conn:
        rows, _ = list_audit_events(conn, action=action, limit=None)
    return rows


def freeze(monkeypatch, at):
    monkeypatch.setattr(internal_auth, "_now", lambda: at)


def assert_invalid_token(r) -> str:
    error = assert_error(r, 400, "invalid_token")
    assert error["message"] == internal_auth.INVALID_RESET_TOKEN
    return r.text


# --- forgot -----------------------------------------------------------------------------


def test_forgot_answers_the_same_for_every_input_and_emails_only_a_valid_account(api):
    valid = add_user(api, "vera")
    add_user(api, "dora", status="disabled")
    add_user(api, "dell", status="deleted")
    add_user(api, "ivy", status="invited")
    typed = [
        "nobody-here",
        "nobody@example.org",
        "reviewer1",  # active, no email
        "dora",
        "dell@example.org",
        "ivy",
        "vera",
    ]
    # one address each: the per-address limit is not what this test is about
    answers = [forgot(api, t, ip=f"198.51.100.{i}") for i, t in enumerate(typed, 1)]
    assert {r.status_code for r in answers} == {202}
    assert len({r.content for r in answers}) == 1
    assert answers[0].json() == {
        "message": "If an account matches, we sent a link. It works for 30 minutes."
    }
    (mail,) = outbox(api)
    assert mail["to"] == "vera@example.org"
    assert f"{BASE}/reset-password#t=" in mail["text"]
    (event,) = audit(api, "auth.password_reset_requested")  # only for the match
    assert event["target_id"] == valid["id"] and event["actor_id"] is None
    assert event["details"] == {"ttl_minutes": 30} and event["ip"] == "198.51.100.7"


@pytest.mark.parametrize(
    "typed", ["vera", "VERA", " vera ", "vera@example.org", "Vera@Example.ORG"]
)
def test_forgot_finds_the_account_by_username_or_email_in_any_case(api, typed):
    add_user(api, "vera")
    assert forgot(api, typed).status_code == 202
    assert [m["to"] for m in outbox(api)] == ["vera@example.org"]


def test_a_new_link_is_valid_for_30_minutes_and_replaces_the_older_one(api):
    add_user(api, "vera")
    first = link_for(api, "vera")
    before = utcnow()
    second = link_for(api, "vera")
    assert token_row(api, first) is None  # deleted
    expires = token_row(api, second)["expires_at"]
    assert timedelta(minutes=29) < expires - before <= timedelta(minutes=30, seconds=5)
    assert_invalid_token(check(api, first))
    assert check(api, second).status_code == 200


def test_an_account_gets_at_most_three_links_an_hour(api, monkeypatch):
    add_user(api, "vera")
    for _ in range(limits.FORGOT_PER_ACCOUNT_PER_HOUR + 1):
        assert forgot(api, "vera", ip="198.51.100.9").status_code == 202
    assert len(reset_mails(api)) == limits.FORGOT_PER_ACCOUNT_PER_HOUR
    assert len(audit(api, "auth.password_reset_requested")) == 3
    freeze(monkeypatch, utcnow() + timedelta(hours=1, minutes=1))
    assert forgot(api, "vera", ip="198.51.100.10").status_code == 202
    assert len(reset_mails(api)) == 4


def test_forgot_is_limited_to_five_an_hour_per_address(api):
    for _ in range(5):
        assert forgot(api, "nobody", ip="198.51.100.1").status_code == 202
    assert_error(forgot(api, "nobody", ip="198.51.100.1"), 429, "rate_limited")
    assert forgot(api, "nobody", ip="198.51.100.2").status_code == 202


def test_a_failure_behind_forgot_never_changes_the_answer(api, monkeypatch, caplog):
    add_user(api, "vera")

    def broken(*_args, **_kw):
        raise RuntimeError("database down vera@example.org")

    monkeypatch.setattr(internal_auth, "get_user_by_email", broken)
    caplog.set_level(logging.WARNING)
    r = forgot(api, "vera@example.org")
    assert r.status_code == 202
    assert r.content == forgot(api, "nobody").content
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "forgot password failed: RuntimeError" in logged
    assert "vera@example.org" not in logged
    assert outbox(api) == []


def test_a_typed_unknown_name_is_never_stored_or_logged(api, caplog):
    caplog.set_level(logging.DEBUG)
    assert forgot(api, "secret-typo-name").status_code == 202
    assert "secret-typo-name" not in repr(audit(api))
    assert "secret-typo-name" not in "\n".join(r.getMessage() for r in caplog.records)


def test_forgot_validates_the_input_size(api):
    assert_error(forgot(api, ""), 422, "invalid_request")
    assert_error(forgot(api, "x" * 255), 422, "invalid_request")


# --- check ------------------------------------------------------------------------------


def test_check_returns_the_username_and_name_and_changes_nothing(api):
    add_user(api, "vera")
    token = link_for(api, "vera")
    r = check(api, token)
    assert r.status_code == 200, r.text
    assert r.json() == {"username": "vera", "display_name": "Vera Person"}
    assert token_row(api, token)["used_at"] is None


def test_every_unusable_link_gets_byte_identical_bodies(api, monkeypatch):
    for name in ("used", "gone", "dis", "exp"):
        add_user(api, name)
    used = link_for(api, "used")
    assert reset(api, used).status_code == 204
    gone, disabled = link_for(api, "gone"), link_for(api, "dis")
    with api.db.engine.begin() as conn:  # status changed behind the links' back
        conn.execute(update(users).where(users.c.username == "gone").values(status="deleted"))
        conn.execute(update(users).where(users.c.username == "dis").values(status="disabled"))
    invite = api.post(
        "/admin/users",
        role="admin",
        json={
            "username": "inv",
            "display_name": "In V",
            "email": "i@example.org",
            "role": "viewer",
        },
    )
    invite_token = invite.json()["invite_url"].split("#t=", 1)[1]
    expired = link_for(api, "exp")

    bodies = {assert_invalid_token(check(api, t)) for t in (used, gone, disabled, invite_token)}
    bodies |= {assert_invalid_token(check(api, t)) for t in ("", "not-a-token", "x" * 43)}
    freeze(monkeypatch, utcnow() + timedelta(minutes=30, seconds=1))
    bodies.add(assert_invalid_token(check(api, expired)))
    assert len(bodies) == 1


# --- reset ------------------------------------------------------------------------------


def test_reset_sets_the_password_ends_sessions_and_clears_the_lockout(api):
    user = give_email(api)
    with api.db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == user["id"])
            .values(failed_attempts=10, locked_until=utcnow() + timedelta(minutes=15))
        )
    assert api.get("/cases", role="reviewer").status_code == 200  # signed in before
    token = link_for(api, "reviewer1")
    before = utcnow()
    r = reset(api, token)
    assert r.status_code == 204 and r.content == b""
    assert "set-cookie" not in r.headers  # never signs the person in
    after = row(api, user["id"])
    assert after["session_version"] == user["session_version"] + 1
    assert after["failed_attempts"] == 0 and after["locked_until"] is None
    assert after["password_changed_at"] >= before
    assert verify_password(after["password_hash"], PASSWORD) == (True, False)
    assert token_row(api, token)["used_at"] is not None
    # every device signed out: the old session's headers are refused at once
    assert_error(api.get("/cases", role="reviewer"), 401, "session_revoked")
    (event,) = audit(api, "auth.password_reset_completed")
    assert event["actor_id"] == user["id"] and event["target_id"] == user["id"]
    assert event["details"] == {} and event["ip"] == IP
    changed = [m for m in outbox(api) if m["subject"].endswith("password was changed")]
    assert [m["to"] for m in changed] == ["reviewer@example.org"]


def test_the_new_password_signs_in_and_the_old_one_does_not(api):
    add_user(api, "vera")
    assert reset(api, link_for(api, "vera")).status_code == 204
    login = "/internal/auth/login"
    assert api.post(login, json={"username": "vera", "password": PASSWORD}).status_code == 200
    old = api.post(login, json={"username": "vera", "password": OLD_PASSWORD})
    assert_error(old, 401, "invalid_credentials")


def test_a_link_works_only_once(api):
    vera = add_user(api, "vera")
    token = link_for(api, "vera")
    assert reset(api, token).status_code == 204
    first_hash = row(api, vera["id"])["password_hash"]
    assert_invalid_token(reset(api, token, "another long sundial meadow phrase"))
    assert row(api, vera["id"])["password_hash"] == first_hash
    assert len(audit(api, "auth.password_reset_completed")) == 1


def test_expired_invite_and_disabled_links_cannot_reset(api, monkeypatch):
    for name in ("exp", "dis"):
        add_user(api, name)
    disabled = link_for(api, "dis")
    assert api.post(f"/admin/users/{row_id(api, 'dis')}/disable", role="admin").status_code == 200
    assert_invalid_token(reset(api, disabled))
    invite = api.post(
        "/admin/users",
        role="admin",
        json={
            "username": "inv",
            "display_name": "In V",
            "email": "i@example.org",
            "role": "viewer",
        },
    )
    assert_invalid_token(reset(api, invite.json()["invite_url"].split("#t=", 1)[1]))
    expired = link_for(api, "exp")
    freeze(monkeypatch, utcnow() + timedelta(minutes=31))
    assert_invalid_token(reset(api, expired))
    assert audit(api, "auth.password_reset_completed") == []


def row_id(api, username: str) -> str:
    with api.db.engine.connect() as conn:
        return conn.execute(select(users.c.id).where(users.c.username == username)).scalar_one()


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("a" * 14, "too_short"),
        ("x" * 129, "too_long"),
        ("my handle is vera forever ok", "contains_username"),
        ("passwordpassword123", "common"),
    ],
)
def test_a_weak_password_is_422_with_the_rule_and_keeps_the_link(api, password, reason):
    vera = add_user(api, "vera")
    token = link_for(api, "vera")
    r = reset(api, token, password)
    assert r.status_code == 422, r.text
    error = r.json()["error"]
    assert error["code"] == "weak_password" and error["reason"] == reason
    assert password not in r.text
    assert row(api, vera["id"])["session_version"] == vera["session_version"]
    assert token_row(api, token)["used_at"] is None
    assert reset(api, token).status_code == 204  # the same link still works


def test_a_user_disabled_while_hashing_rolls_back_the_token(api, monkeypatch):
    vera = add_user(api, "vera")
    token = link_for(api, "vera")
    real_hash = internal_auth.hash_password

    def hash_while_admin_disables(password):
        with api.db.engine.begin() as conn:
            conn.execute(update(users).where(users.c.id == vera["id"]).values(status="disabled"))
        return real_hash(password)

    monkeypatch.setattr(internal_auth, "hash_password", hash_while_admin_disables)
    assert_invalid_token(reset(api, token))
    assert token_row(api, token)["used_at"] is None
    assert verify_password(row(api, vera["id"])["password_hash"], OLD_PASSWORD)[0]


def test_a_parallel_reset_that_wins_first_makes_this_one_fail(api, monkeypatch):
    vera = add_user(api, "vera")
    token = link_for(api, "vera")
    real_hash = internal_auth.hash_password

    def hash_while_another_wins(password):
        with api.db.engine.begin() as conn:
            conn.execute(
                update(auth_tokens)
                .where(auth_tokens.c.token_hash == hash_token(token))
                .values(used_at=utcnow())
            )
        return real_hash(password)

    monkeypatch.setattr(internal_auth, "hash_password", hash_while_another_wins)
    assert_invalid_token(reset(api, token))
    assert row(api, vera["id"])["session_version"] == vera["session_version"]


def test_no_email_address_still_resets_without_a_changed_email(api):
    """An admin's reset link works for an account without an email; nothing is mailed."""
    reviewer = api.users["reviewer"]
    r = api.post(f"/admin/users/{reviewer['id']}/password-reset", role="admin")
    token = r.json()["reset_url"].split("#t=", 1)[1]
    assert reset(api, token).status_code == 204
    assert outbox(api) == []


# --- rate limit, API key, secrets -------------------------------------------------------


@pytest.mark.parametrize("call", [check, reset])
def test_check_and_reset_are_limited_to_ten_a_minute_per_address(api, call):
    for _ in range(10):
        assert call(api, "unknown-token", ip="198.51.100.1").status_code == 400
    assert_error(call(api, "unknown-token", ip="198.51.100.1"), 429, "rate_limited")
    assert call(api, "unknown-token", ip="198.51.100.2").status_code == 400


@pytest.mark.parametrize("path", [FORGOT, CHECK, RESET])
def test_the_api_key_is_required(api, path):
    assert_error(api.post(path, json={}, key=None), 401, "missing_api_key")
    assert_error(api.post(path, json={}, key="wrong-key"), 401, "invalid_api_key")


def test_no_identity_headers_are_needed(api):
    assert api.post(FORGOT, json={"username_or_email": "x"}, key=KEY).status_code == 202


def test_no_token_or_password_in_any_response_log_record_or_audit_row(api, caplog):
    add_user(api, "vera")
    caplog.set_level(logging.DEBUG)
    token = link_for(api, "vera")
    weak = "my handle is vera forever ok"
    responses = [check(api, token), reset(api, token, weak), reset(api, token), check(api, token)]
    assert [r.status_code for r in responses] == [200, 422, 204, 400]
    logged = "\n".join(r.getMessage() for r in caplog.records)
    stored = repr(audit(api))
    with api.db.engine.connect() as conn:
        stored += repr([dict(r._mapping) for r in conn.execute(select(auth_tokens))])
    for secret in (token, PASSWORD, weak):
        for r in responses:
            assert secret not in r.text
        assert secret not in logged
        assert secret not in stored
