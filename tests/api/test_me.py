"""GET /me, POST /me/profile, /me/password and /me/sign-out-everywhere (Reviewer Accounts
Guide ch. 10, ACC-13).

What matters: every route touches only the caller's own row (a body cannot name another
user, or a username, role or email); a viewer may use them all; a password change and sign
out everywhere raise the session version so the old session is refused at once; a wrong
current password counts towards the lockout; a weak password says which rule failed; no
password reaches a response, a log record or an audit row.
"""

from __future__ import annotations

import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import update

from priorauth.accounts.passwords import hash_password, verify_password
from priorauth.api import limits
from priorauth.api.routes import internal_auth
from priorauth.storage.accounts import get_user, list_audit_events, users, utcnow

from .support import assert_error, make_api

PASSWORD = "copper kettle harbor evening"  # gitleaks:allow (test password)
NEW_PASSWORD = "violet tractor sundial meadow"  # gitleaks:allow (test password)
IP = "203.0.113.7"


def backend_api(tmp_path, **settings):
    """Backend sign-in, outbox email, and every seeded user with an email and PASSWORD."""
    api = make_api(tmp_path, email_mode="outbox", **settings)
    with api.db.engine.begin() as conn:
        for role, user in api.users.items():
            conn.execute(
                update(users)
                .where(users.c.id == user["id"])
                .values(email=f"{role}@example.org", password_hash=hash_password(PASSWORD))
            )
    return api


@pytest.fixture
def api(tmp_path):
    return backend_api(tmp_path)


def row(api, role: str) -> dict:
    with api.db.engine.connect() as conn:
        return get_user(conn, api.users[role]["id"])


def audit(api, action: str | None = None) -> list[dict]:
    with api.db.engine.connect() as conn:
        items, _ = list_audit_events(conn, limit=500)
    return [e for e in items if action is None or e["action"] == action]


def outbox(api) -> list[dict]:
    folder = api.tmp_path / "cache" / "outbox"
    return [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]


def change(api, role="reviewer", current=PASSWORD, new=NEW_PASSWORD, **kw):
    body = {"current_password": current, "new_password": new}
    return api.post("/me/password", role=role, json=body, **kw)


# --- GET /me ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["admin", "reviewer", "viewer"])
def test_every_role_reads_its_own_account(api, role):
    r = api.get("/me", role=role)
    assert r.status_code == 200, r.text
    body = r.json()
    me = api.users[role]
    assert body["id"] == me["id"] and body["username"] == me["username"]
    assert body["role"] == role and body["email"] == f"{role}@example.org"
    assert "password_hash" not in body and "session_version" not in body


def test_me_shows_the_last_sign_in_and_its_address(api):
    r = api.post(
        "/internal/auth/login",
        json={"username": "viewer1", "password": PASSWORD},
        headers={"X-Client-IP": IP},
    )
    assert r.status_code == 200, r.text
    body = api.get("/me", role="viewer").json()
    assert body["last_login_at"] is not None
    assert body["last_login_ip"] == IP


def test_me_before_any_sign_in_has_no_last_sign_in(api):
    body = api.get("/me", role="reviewer").json()
    assert body["last_login_at"] is None and body["last_login_ip"] is None


def test_me_needs_a_live_session(api):
    assert_error(api.get("/me", role=None), 401, "session_revoked")
    stale = {"X-Session-Version": "99"}
    assert_error(api.get("/me", role="reviewer", headers=stale), 401, "session_revoked")


def test_a_name_without_an_account_is_refused(tmp_path):
    # Before ACC-17 a demo sign-in (X-Reviewer only) got 409 account_unavailable here; that
    # sign-in is gone, so the same request is now an ended session.
    api = make_api(tmp_path)
    assert_error(api.get("/me", role=None, reviewer="Dana"), 401, "session_revoked")
    r = api.post("/me/sign-out-everywhere", role=None, reviewer="Dana")
    assert_error(r, 401, "session_revoked")


# --- POST /me/profile ----------------------------------------------------------------------


@pytest.mark.parametrize("role", ["admin", "reviewer", "viewer"])
def test_display_name_is_trimmed_saved_and_audited(api, role):
    r = api.post("/me/profile", role=role, json={"display_name": "  A. Person  "})
    assert r.status_code == 200, r.text
    assert r.json()["display_name"] == "A. Person"
    assert row(api, role)["display_name"] == "A. Person"
    [event] = audit(api, "user.profile_updated")
    assert event["actor_id"] == event["target_id"] == api.users[role]["id"]
    assert event["details"] == {"fields": ["display_name"]}


@pytest.mark.parametrize("name", ["", "   ", "x" * 101])
def test_display_name_must_be_1_to_100_characters(api, name):
    r = api.post("/me/profile", role="reviewer", json={"display_name": name})
    assert r.status_code == 422
    assert row(api, "reviewer")["display_name"] == "Test Reviewer"


@pytest.mark.parametrize(
    "extra",
    [
        {"user_id": "OTHER"},
        {"id": "OTHER"},
        {"username": "hacker"},
        {"role": "admin"},
        {"email": "new@example.org"},
    ],
)
def test_profile_body_cannot_reach_another_account_or_other_fields(api, extra):
    extra = {k: (api.users["admin"]["id"] if v == "OTHER" else v) for k, v in extra.items()}
    r = api.post("/me/profile", role="viewer", json={"display_name": "New Name", **extra})
    assert r.status_code == 422  # unknown fields are refused, never applied
    viewer, admin = row(api, "viewer"), row(api, "admin")
    assert viewer["display_name"] == "Test Viewer" and viewer["role"] == "viewer"
    assert viewer["username"] == "viewer1" and viewer["email"] == "viewer@example.org"
    assert admin["display_name"] == "Test Admin"


# --- POST /me/password ---------------------------------------------------------------------


@pytest.mark.parametrize("role", ["admin", "reviewer", "viewer"])
def test_change_password_sets_it_and_ends_every_session(api, role):
    before = row(api, role)
    r = change(api, role=role)
    assert r.status_code == 204, r.text
    after = row(api, role)
    assert verify_password(after["password_hash"], NEW_PASSWORD)[0]
    assert after["session_version"] == before["session_version"] + 1
    assert after["password_changed_at"] is not None
    # The old session (this one too) is over at once.
    assert_error(api.get("/me", role=role), 401, "session_revoked")
    [event] = audit(api, "auth.password_changed")
    assert event["actor_id"] == event["target_id"] == before["id"]
    [mail] = outbox(api)
    assert mail["to"] == f"{role}@example.org" and "changed" in mail["subject"].lower()


def test_wrong_current_password_counts_towards_the_lockout(tmp_path):
    api = backend_api(tmp_path, lockout_threshold=3)
    for _ in range(2):
        assert_error(change(api, current="not my password"), 401, "invalid_credentials")
    assert row(api, "reviewer")["failed_attempts"] == 2
    failures = audit(api, "auth.login_failed")
    assert [e["details"]["reason"] for e in failures] == ["wrong_current_password"] * 2
    assert_error(change(api, current="not my password"), 401, "invalid_credentials")
    locked = row(api, "reviewer")
    assert locked["locked_until"] is not None and len(audit(api, "auth.locked")) == 1
    # Locked: even the right password is refused, and nothing changes.
    assert_error(change(api), 401, "invalid_credentials")
    assert verify_password(row(api, "reviewer")["password_hash"], PASSWORD)[0]
    assert row(api, "reviewer")["session_version"] == locked["session_version"]


def test_change_password_clears_earlier_failed_attempts(api):
    assert_error(change(api, current="nope"), 401, "invalid_credentials")
    assert change(api).status_code == 204
    assert row(api, "reviewer")["failed_attempts"] == 0


def test_a_lock_that_ran_out_lets_the_right_password_through(api):
    with api.db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == api.users["reviewer"]["id"])
            .values(locked_until=utcnow() - timedelta(minutes=1), failed_attempts=10)
        )
    assert change(api).status_code == 204


@pytest.mark.parametrize(
    ("new", "reason"),
    [
        ("short", "too_short"),
        ("x" * 129, "too_long"),
        ("reviewer1 likes long words", "contains_username"),
        ("password123456789!", "common"),
    ],
)
def test_weak_new_password_says_which_rule_failed(api, new, reason):
    r = change(api, new=new)
    assert r.status_code == 422, r.text
    body = r.json()["error"]
    assert body["code"] == "weak_password" and body["reason"] == reason
    assert verify_password(row(api, "reviewer")["password_hash"], PASSWORD)[0]
    assert row(api, "reviewer")["failed_attempts"] == 0  # the current one was right


def test_password_body_cannot_name_another_user(api):
    body = {
        "current_password": PASSWORD,
        "new_password": NEW_PASSWORD,
        "user_id": api.users["admin"]["id"],
    }
    r = api.post("/me/password", role="viewer", json=body)
    assert r.status_code == 422
    assert verify_password(row(api, "admin")["password_hash"], PASSWORD)[0]
    assert verify_password(row(api, "viewer")["password_hash"], PASSWORD)[0]


def test_no_password_in_responses_logs_or_audit(api, caplog):
    caplog.set_level(logging.DEBUG)
    responses = [change(api, current="wrong guess here"), change(api, new="short")]
    responses.append(change(api))
    texts = [r.text for r in responses] + [caplog.text, json.dumps(audit(api), default=str)]
    for secret in (PASSWORD, NEW_PASSWORD, "wrong guess here"):
        assert all(secret not in t for t in texts)


# --- POST /me/sign-out-everywhere ----------------------------------------------------------


@pytest.mark.parametrize("role", ["admin", "reviewer", "viewer"])
def test_sign_out_everywhere_raises_the_version(api, role):
    before = row(api, role)
    r = api.post("/me/sign-out-everywhere", role=role, json={"user_id": api.users["admin"]["id"]})
    assert r.status_code == 204, r.text
    assert row(api, role)["session_version"] == before["session_version"] + 1
    if role != "admin":  # the body is ignored: the admin is untouched
        assert row(api, "admin")["session_version"] == api.users["admin"]["session_version"]
    assert_error(api.get("/me", role=role), 401, "session_revoked")
    [event] = audit(api, "auth.session_revoked")
    assert event["details"] == {"reason": "self"} and event["actor_id"] == before["id"]


def test_internal_session_check_refuses_the_old_version(api):
    assert api.post("/me/sign-out-everywhere", role="reviewer").status_code == 204
    user = api.users["reviewer"]
    r = api.post(
        "/internal/auth/session",
        json={"user_id": user["id"], "session_version": user["session_version"]},
    )
    assert_error(r, 401, "session_revoked")


# --- rate limit ----------------------------------------------------------------------------


def test_profile_posts_are_rate_limited_per_person(api):
    count = int(limits.ME.split("/")[0])
    for i in range(count):
        r = api.post("/me/profile", role="reviewer", json={"display_name": f"Name {i}"})
        assert r.status_code == 200
    r = api.post("/me/profile", role="reviewer", json={"display_name": "One more"})
    assert r.status_code == 429
    # Another person has their own count.
    assert api.post("/me/profile", role="viewer", json={"display_name": "V"}).status_code == 200


def test_clock_is_shared_with_sign_in(tmp_path, monkeypatch):
    """A lock set by /me/password ends when the sign-in clock says so (same _now)."""
    api = backend_api(tmp_path, lockout_threshold=1)
    assert_error(change(api, current="nope"), 401, "invalid_credentials")
    later = utcnow() + timedelta(hours=2)
    monkeypatch.setattr(internal_auth, "_now", lambda: later)
    assert change(api).status_code == 204
