"""Audit log: case events written by the routes and GET /admin/audit (Reviewer Accounts
Guide ch. 9, ACC-07).

Case events are written after the route's work succeeded and never break it; they carry
only allow-listed details (never a note, a chat question or answer). The list endpoint is
admins only, newest first, with filters and paging.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from priorauth.accounts import audit
from priorauth.api.routes import cases as case_routes
from priorauth.service.uploads import BlobUrlFetcher
from priorauth.storage.accounts import add_audit_event, audit_events, list_audit_events

from .support import ROOT, assert_error, make_api

SAMPLE_PDF = (ROOT / "data/cases/case_001/documents/referral_order.pdf").read_bytes()
BLOB = "https://store123.private.blob.vercel-storage.com/uploads/"
NOTE_MARKER = "NOTE-MARKER-7f3a"
QUESTION_MARKER = "QUESTION-MARKER-91c2"


@pytest.fixture
def backend(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)  # POST /cases reads sample cases from data/cases
    api = make_api(tmp_path, auth_source="backend")
    api.app.dependency_overrides[case_routes.fetcher_dep] = lambda: BlobUrlFetcher(
        "t",
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=SAMPLE_PDF))
        ),
    )
    return api


def _rows(api, **filters) -> list[dict]:
    with api.db.engine.connect() as conn:
        return list_audit_events(conn, limit=None, **filters)[0]


def _walk(api, role: str = "reviewer", note: str | None = None, question: str = "Why?") -> str:
    """Create, run, ask, approve and download one case as `role`; returns its id."""
    r = api.post("/cases", role=role, json={"sample_case": "case_001"})
    assert r.status_code == 201, r.text
    case_id = r.json()["case_id"]
    r = api.post(f"/cases/{case_id}/runs", role=role)
    assert r.status_code == 200 and "awaiting_approval" in r.text, r.text
    r = api.post(f"/cases/{case_id}/chat", role=role, json={"question": question})
    assert r.status_code == 200, r.text
    body: dict = {"decision": "approved"}
    if note is not None:
        body["note"] = note
    r = api.post(f"/cases/{case_id}/approval", role=role, json=body)
    assert r.status_code == 200, r.text
    r = api.get(f"/cases/{case_id}/packet.pdf", role=role)
    assert r.status_code == 200 and r.content.startswith(b"%PDF"), r.text
    return case_id


CASE_ACTIONS = [
    "case.created",
    "case.run_started",
    "case.chat_asked",
    "case.decided",
    "case.packet_downloaded",
]


# --- case events --------------------------------------------------------------------------


def test_each_case_action_writes_one_row(backend):
    case_id = _walk(backend, role="reviewer")
    reviewer = backend.users["reviewer"]
    rows = _rows(backend)
    assert [r["action"] for r in reversed(rows)] == CASE_ACTIONS
    for row in rows:
        assert (row["actor_id"], row["actor_username"]) == (reviewer["id"], "reviewer1")
        assert (row["target_type"], row["target_id"], row["target_label"]) == (
            "case",
            case_id,
            case_id,
        )
        assert row["outcome"] == "success"
    details = {r["action"]: r["details"] for r in rows}
    assert details == {
        "case.created": {"source": "sample"},
        "case.run_started": {},
        "case.chat_asked": {},
        "case.decided": {"decision": "approved"},
        "case.packet_downloaded": {},
    }


def test_an_admin_is_recorded_as_themself(backend):
    _walk(backend, role="admin")
    admin = backend.users["admin"]
    assert {(r["actor_id"], r["actor_username"]) for r in _rows(backend)} == {
        (admin["id"], "admin1")
    }


def test_an_upload_records_the_document_count(backend):
    files = [{"url": BLOB + f"f{i}.pdf", "name": f"f{i}.pdf"} for i in range(2)]
    r = backend.post("/cases", role="reviewer", json={"files": files})
    assert r.status_code == 201, r.text
    (row,) = _rows(backend, action="case.created")
    assert row["details"] == {"source": "upload", "documents": 2}
    assert row["target_id"] == r.json()["case_id"]


def test_client_ip_and_browser_are_kept(backend):
    r = backend.post(
        "/cases",
        role="reviewer",
        headers={"X-Client-IP": "198.51.100.4", "User-Agent": "x" * 300},
        json={"sample_case": "case_001"},
    )
    assert r.status_code == 201
    (row,) = _rows(backend, action="case.created")
    assert row["ip"] == "198.51.100.4" and row["user_agent"] == "x" * 200


def test_demo_mode_records_the_reviewer_name(api, monkeypatch):
    monkeypatch.chdir(ROOT)
    r = api.post("/cases", reviewer="Dana Reviewer", json={"sample_case": "case_001"})
    assert r.status_code == 201
    (row,) = _rows(api, action="case.created")
    assert (row["actor_id"], row["actor_username"]) == (None, "Dana Reviewer")


def test_failed_actions_write_no_case_event(backend):
    case_id = backend.new_case()
    # Not at the approval gate yet: chat and approval are 409, no packet yet is 404.
    assert (
        backend.post(
            f"/cases/{case_id}/chat", role="reviewer", json={"question": "Why?"}
        ).status_code
        == 409
    )
    r = backend.post(f"/cases/{case_id}/approval", role="reviewer", json={"decision": "approved"})
    assert r.status_code == 409
    assert backend.get(f"/cases/{case_id}/packet.pdf", role="reviewer").status_code == 404
    r = backend.post("/cases", role="reviewer", json={"sample_case": "case_404"})
    assert r.status_code != 201
    assert [r["action"] for r in _rows(backend)] == []


def test_a_refused_case_action_is_access_denied_only(backend):
    assert_error(
        backend.post("/cases", role="viewer", json={"sample_case": "case_001"}), 403, "forbidden"
    )
    assert [r["action"] for r in _rows(backend)] == ["access.denied"]


def test_an_audit_failure_never_breaks_a_case_action(backend, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise RuntimeError("database is down")

    monkeypatch.setattr(audit, "record", broken)
    caplog.set_level(logging.WARNING, logger="priorauth.api.routes._audit")
    _walk(backend, role="reviewer")  # every step still answers as before
    assert _rows(backend) == []
    for action in CASE_ACTIONS:
        assert f"audit {action} not written: RuntimeError" in caplog.text
    assert "database is down" not in caplog.text


def test_no_note_or_chat_text_reaches_the_audit_log(backend):
    _walk(
        backend,
        role="reviewer",
        note=f"Looks fine {NOTE_MARKER}",
        question=f"What supports C2.1? {QUESTION_MARKER}",
    )
    with backend.db.engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(select(audit_events))]
    assert len(rows) == len(CASE_ACTIONS)
    for row in rows:
        for column, value in row.items():
            assert NOTE_MARKER not in str(value), column
            assert QUESTION_MARKER not in str(value), column


# --- GET /admin/audit -----------------------------------------------------------------------

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _seed(api) -> None:
    """Five rows an hour apart, oldest first."""
    rows = [
        ("admin1", "user.role_changed", "user", "usr_r", "reviewer1", {"from": "reviewer"}),
        ("reviewer1", "auth.login_succeeded", "user", "usr_r", "reviewer1", {}),
        (None, "auth.login_failed", None, None, None, {"reason": "unknown_user"}),
        ("reviewer1", "case.decided", "case", "case_7cba", "case_7cba", {"decision": "approved"}),
        ("Reviewer1", "case.created", "case", "case_8d00", "case_8d00", {"source": "sample"}),
    ]
    with api.db.engine.begin() as conn:
        for i, (actor, action, ttype, tid, label, details) in enumerate(rows):
            add_audit_event(
                conn,
                action=action,
                outcome="failure" if action == "auth.login_failed" else "success",
                actor_username=actor,
                target_type=ttype,
                target_id=tid,
                target_label=label,
                details=details,
                at=T0 + timedelta(hours=i),
            )


def _list(api, **params):
    r = api.get("/admin/audit", role="admin", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_list_is_newest_first_with_every_column(backend):
    _seed(backend)
    body = _list(backend)
    assert (body["total"], body["offset"], body["limit"]) == (5, 0, 50)
    assert [i["action"] for i in body["items"]] == [
        "case.created",
        "case.decided",
        "auth.login_failed",
        "auth.login_succeeded",
        "user.role_changed",
    ]
    item = body["items"][1]
    assert set(item) == {
        "id",
        "at",
        "actor_id",
        "actor_username",
        "action",
        "target_type",
        "target_id",
        "target_label",
        "outcome",
        "ip",
        "user_agent",
        "details",
    }
    assert item["details"] == {"decision": "approved"}
    assert datetime.fromisoformat(item["at"]) == T0 + timedelta(hours=3)


def test_list_filters(backend):
    _seed(backend)

    def actions(**params):
        return [i["action"] for i in _list(backend, **params)["items"]]

    assert actions(actor="reviewer1") == ["case.created", "case.decided", "auth.login_succeeded"]
    assert actions(action="case.decided") == ["case.decided"]
    assert actions(target="REVIEWER1") == ["auth.login_succeeded", "user.role_changed"]
    assert actions(target="case_7cba") == ["case.decided"]
    # from is inclusive, to exclusive; a time without a zone is UTC.
    assert actions(**{"from": "2026-12-10T10:00:00Z", "to": "2026-12-10T12:00:00Z"}) == [
        "auth.login_failed",
        "auth.login_succeeded",
    ]
    assert actions(**{"from": "2026-12-10T13:00:00"}) == ["case.created"]
    assert actions(**{"to": "2026-12-10"}) == []
    assert actions(**{"from": "2026-12-10"}) != []
    assert _list(backend, actor="nobody") == {"items": [], "total": 0, "offset": 0, "limit": 50}


def test_list_paging(backend):
    _seed(backend)
    page = _list(backend, offset=1, limit=2)
    assert page["total"] == 5 and (page["offset"], page["limit"]) == (1, 2)
    assert [i["action"] for i in page["items"]] == ["case.decided", "auth.login_failed"]
    assert _list(backend, offset=10)["items"] == []
    assert len(_list(backend, limit=200)["items"]) == 5


@pytest.mark.parametrize(
    "params",
    [{"limit": 0}, {"limit": 201}, {"offset": -1}, {"from": "yesterday"}, {"actor": "a" * 65}],
    ids=["limit-0", "limit-201", "offset-negative", "bad-date", "actor-too-long"],
)
def test_bad_list_parameters_are_422(backend, params):
    r = backend.get("/admin/audit", role="admin", params=params)
    assert_error(r, 422, "invalid_request")


@pytest.mark.parametrize("role", ["reviewer", "viewer"])
def test_only_admins_read_the_audit_log(backend, role):
    _seed(backend)
    assert_error(backend.get("/admin/audit", role=role), 403, "forbidden")


def test_demo_mode_has_no_admin(api):
    assert_error(api.get("/admin/audit", reviewer="Dana Reviewer"), 403, "forbidden")


def test_reading_the_log_writes_nothing(backend):
    _seed(backend)
    _list(backend)
    assert _list(backend)["total"] == 5


def test_there_is_no_way_to_change_a_row(backend):
    for method in ("PUT", "PATCH", "DELETE", "POST"):
        assert backend.request(method, "/admin/audit", role="admin").status_code == 405
