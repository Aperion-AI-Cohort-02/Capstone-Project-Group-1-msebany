"""audit.record: allow-listed details per action, actors, client address, transactions."""

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("starlette")

from starlette.requests import Request

from priorauth.accounts.audit import DETAIL_KEYS, record
from priorauth.storage.accounts import create_user, list_audit_events
from priorauth.storage.db import Database


@pytest.fixture
def db():
    d = Database("sqlite://")
    d.create_all()
    return d


def _request(**headers) -> Request:
    raw = [(k.lower().replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "method": "POST", "path": "/x", "headers": raw})


def _rows(db):
    with db.engine.connect() as conn:
        return list_audit_events(conn)[0]


def test_record_with_a_database_and_a_user_actor(db):
    with db.engine.begin() as conn:
        admin = create_user(conn, username="admin", display_name="A", role="admin")
    request = _request(x_client_ip="203.0.113.7", user_agent="b" * 300)
    event_id = record(
        db, admin, "user.role_changed", "user", "usr_r1", "reviewer1", "success", request,
        **{"from": "reviewer", "to": "viewer"},
    )  # fmt: skip
    (row,) = _rows(db)
    assert row["id"] == event_id
    assert (row["actor_id"], row["actor_username"]) == (admin["id"], "admin")
    assert (row["target_type"], row["target_id"], row["target_label"]) == (
        "user",
        "usr_r1",
        "reviewer1",
    )
    assert row["details"] == {"from": "reviewer", "to": "viewer"}
    assert row["ip"] == "203.0.113.7" and row["user_agent"] == "b" * 200


def test_record_inside_the_callers_transaction_rolls_back_with_it(db):
    with pytest.raises(RuntimeError), db.engine.begin() as conn:
        record(conn, "system:cli", "user.unlocked", "user", "u", "x", "success", None)
        raise RuntimeError("the change failed")
    assert _rows(db) == []  # neither the change nor its audit row


@pytest.mark.parametrize(
    ("actor", "expected"),
    [
        (None, (None, None)),
        ("system:cli", (None, "system:cli")),
        ({"id": "usr_1", "username": "reviewer1"}, ("usr_1", "reviewer1")),
    ],
)
def test_actor_forms(db, actor, expected):
    record(db, actor, "auth.login_failed", None, None, None, "failure", None, reason="unknown_user")
    (row,) = _rows(db)
    assert (row["actor_id"], row["actor_username"]) == expected


def test_object_actor(db):
    class User:
        id = "usr_2"
        username = "viewer1"

    record(db, User(), "case.chat_asked", "case", "case_1", "case_1", "success", None)
    assert _rows(db)[0]["actor_username"] == "viewer1"


def test_no_client_headers_store_nothing(db):
    record(db, None, "auth.login_succeeded", None, None, None, "success", _request())
    (row,) = _rows(db)
    assert (row["ip"], row["user_agent"], row["details"]) == (None, None, {})


def test_unknown_action_is_refused(db):
    with pytest.raises(ValueError, match="unknown audit action"):
        record(db, None, "user.teleported", None, None, None, "success", None)


@pytest.mark.parametrize(
    ("action", "details"),
    [
        ("case.decided", {"decision": "approved", "note": "clinical text"}),
        ("case.chat_asked", {"question": "why?"}),
        ("auth.login_failed", {"password": "hunter2"}),
        ("user.invited", {"token": "abc"}),
    ],
)
def test_details_outside_the_allow_list_are_refused(db, action, details):
    with pytest.raises(ValueError, match="not allowed"):
        record(db, None, action, None, None, None, "success", None, **details)
    assert _rows(db) == []


def test_allow_list_covers_the_guide_and_the_cli_actions():
    guide = {
        "auth.login_succeeded", "auth.login_failed", "auth.locked", "auth.session_revoked",
        "auth.password_changed", "auth.password_reset_requested",
        "auth.password_reset_completed", "user.invited", "user.invite_resent",
        "user.invite_accepted", "user.role_changed", "user.disabled", "user.enabled",
        "user.unlocked", "user.deleted", "user.profile_updated", "case.created",
        "case.run_started", "case.decided", "case.chat_asked", "case.packet_downloaded",
        "access.denied", "audit.exported",
    }  # fmt: skip
    cli = {"user.imported", "user.created"}
    assert set(DETAIL_KEYS) == guide | cli
    for keys in DETAIL_KEYS.values():
        assert not keys & {"password", "token", "note", "question", "answer", "text", "hash"}
