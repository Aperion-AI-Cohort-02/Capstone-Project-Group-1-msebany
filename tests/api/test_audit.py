"""Audit log: case events written by the routes and GET /admin/audit (Reviewer Accounts
Guide ch. 9, ACC-07).

Case events are written after the route's work succeeded and never break it; they carry
only allow-listed details (never a note, a chat question or answer). The list endpoint is
admins only, newest first, with filters and paging.
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from priorauth.accounts import audit
from priorauth.api.routes import audit as audit_routes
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
    api = make_api(tmp_path)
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


def test_case_events_record_the_signed_in_account(api, monkeypatch):
    # Before ACC-17 a demo sign-in recorded only a name (actor_id None); now every case event
    # names the account, and a name alone creates nothing.
    monkeypatch.chdir(ROOT)
    r = api.post("/cases", role=None, reviewer="Dana Reviewer", json={"sample_case": "case_001"})
    assert_error(r, 401, "session_revoked")
    assert _rows(api, action="case.created") == []
    r = api.post("/cases", json={"sample_case": "case_001"})
    assert r.status_code == 201
    (row,) = _rows(api, action="case.created")
    assert (row["actor_id"], row["actor_username"]) == (api.users["reviewer"]["id"], "reviewer1")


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


def test_user_filter_is_the_actor_or_the_user_target(backend):
    _seed(backend)

    def actions(**params):
        return [i["action"] for i in _list(backend, **params)["items"]]

    # What reviewer1 did (any letter case) and what admin1 did to reviewer1's account.
    assert actions(user="reviewer1") == [
        "case.created",
        "case.decided",
        "auth.login_succeeded",
        "user.role_changed",
    ]
    assert actions(user="usr_r") == ["auth.login_succeeded", "user.role_changed"]
    assert actions(user="admin1") == ["user.role_changed"]
    # A case id is a target, but not a user: no match.
    assert actions(user="case_7cba") == []
    # Combined with the other filters (AND).
    assert actions(user="reviewer1", actor="admin1") == ["user.role_changed"]


def test_list_paging(backend):
    _seed(backend)
    page = _list(backend, offset=1, limit=2)
    assert page["total"] == 5 and (page["offset"], page["limit"]) == (1, 2)
    assert [i["action"] for i in page["items"]] == ["case.decided", "auth.login_failed"]
    assert _list(backend, offset=10)["items"] == []
    assert len(_list(backend, limit=200)["items"]) == 5


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
        {"from": "yesterday"},
        {"actor": "a" * 65},
        {"user": "u" * 65},
    ],
    ids=["limit-0", "limit-201", "offset-negative", "bad-date", "actor-too-long", "user-too-long"],
)
def test_bad_list_parameters_are_422(backend, params):
    r = backend.get("/admin/audit", role="admin", params=params)
    assert_error(r, 422, "invalid_request")


@pytest.mark.parametrize("role", ["reviewer", "viewer"])
def test_only_admins_read_the_audit_log(backend, role):
    _seed(backend)
    assert_error(backend.get("/admin/audit", role=role), 403, "forbidden")


def test_a_name_alone_has_no_admin(api):
    r = api.get("/admin/audit", role=None, reviewer="Dana Reviewer")
    assert_error(r, 401, "session_revoked")
    assert_error(api.get("/admin/audit"), 403, "forbidden")  # a reviewer is not an admin


def test_reading_the_log_writes_nothing(backend):
    _seed(backend)
    _list(backend)
    assert _list(backend)["total"] == 5


def test_there_is_no_way_to_change_a_row(backend):
    for method in ("PUT", "PATCH", "DELETE", "POST"):
        assert backend.request(method, "/admin/audit", role="admin").status_code == 405


# --- GET /admin/audit.csv --------------------------------------------------------------------


def _export(api, **params) -> tuple[list[str], list[dict[str, str]]]:
    r = api.get("/admin/audit.csv", role="admin", params=params)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].startswith('attachment; filename="audit-')
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    reader = csv.DictReader(io.StringIO(r.text))
    return list(reader.fieldnames or []), list(reader)


def test_csv_has_every_row_newest_first(backend):
    _seed(backend)
    columns, rows = _export(backend)
    assert columns == list(audit_routes.CSV_COLUMNS)
    assert [r["action"] for r in rows] == [
        "case.created",
        "case.decided",
        "auth.login_failed",
        "auth.login_succeeded",
        "user.role_changed",
    ]
    decided = rows[1]
    assert decided["time_utc"] == "2026-12-10T12:00:00Z"
    assert (decided["actor"], decided["target_type"], decided["target"]) == (
        "reviewer1",
        "case",
        "case_7cba",
    )
    assert (decided["outcome"], decided["details"]) == ("success", '{"decision":"approved"}')
    assert rows[2]["actor"] == "" and rows[2]["outcome"] == "failure"


def test_csv_uses_the_same_filters(backend):
    _seed(backend)
    _, rows = _export(backend, user="reviewer1", **{"from": "2026-12-10T11:00:00Z"})
    assert [r["action"] for r in rows] == ["case.created", "case.decided"]
    _, rows = _export(backend, action="user.role_changed")
    assert [r["target"] for r in rows] == ["reviewer1"]


@pytest.mark.parametrize("start", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_cells_never_start_a_formula(backend, start):
    payload = f'{start}HYPERLINK("http://x.invalid")'
    with backend.db.engine.begin() as conn:
        add_audit_event(
            conn,
            action="auth.login_succeeded",
            outcome="success",
            actor_username=payload,
            target_type="user",
            target_id="usr_x",
            target_label=payload,
            user_agent=payload,
            ip=payload,
        )
    _, rows = _export(backend, action="auth.login_succeeded")
    (row,) = rows
    for column in ("actor", "target", "user_agent", "ip"):
        assert row[column] == "'" + payload, column


def test_safe_cell_leaves_plain_text_alone():
    assert audit_routes.safe_cell("reviewer1") == "reviewer1"
    assert audit_routes.safe_cell(None) == ""
    assert audit_routes.safe_cell(3) == "3"
    assert audit_routes.safe_cell("a=b") == "a=b"
    assert audit_routes.safe_cell("-1") == "'-1"


def test_csv_details_keep_only_the_allow_list(backend):
    with backend.db.engine.begin() as conn:
        add_audit_event(
            conn,
            action="user.role_changed",
            outcome="success",
            actor_username="admin1",
            details={"from": "reviewer", "to": "viewer", "password": "hunter2"},
        )
    _, rows = _export(backend, action="user.role_changed")
    assert rows[0]["details"] == '{"from":"reviewer","to":"viewer"}'


def test_export_is_audited_with_the_row_count(backend):
    _seed(backend)
    _export(backend, user="reviewer1")
    admin = backend.users["admin"]
    (row,) = _rows(backend, action="audit.exported")
    assert (row["actor_id"], row["actor_username"]) == (admin["id"], "admin1")
    assert (row["outcome"], row["details"]) == ("success", {"rows": 4})
    assert row["target_type"] is None
    # The export's own row is not in that export, but is in the next one.
    _, rows = _export(backend)
    assert rows[0]["action"] == "audit.exported"


def test_export_stops_at_the_row_cap(backend, monkeypatch):
    monkeypatch.setattr(audit_routes, "MAX_CSV_ROWS", 3)
    _seed(backend)
    _, rows = _export(backend)
    assert [r["action"] for r in rows] == ["case.created", "case.decided", "auth.login_failed"]
    (row,) = _rows(backend, action="audit.exported")
    assert row["details"] == {"rows": 3}


def test_no_export_when_its_audit_row_cannot_be_written(backend, monkeypatch):
    def broken(*_a, **_kw):
        raise RuntimeError("database gone")

    monkeypatch.setattr(audit_routes.audit, "record", broken)
    _seed(backend)
    r = backend.get("/admin/audit.csv", role="admin")
    assert r.status_code == 500
    assert "reviewer1" not in r.text


@pytest.mark.parametrize("role", ["reviewer", "viewer"])
def test_only_admins_export(backend, role):
    _seed(backend)
    r = backend.get("/admin/audit.csv", role=role)
    assert_error(r, 403, "forbidden")
    assert "reviewer1" not in r.text
    assert _rows(backend, action="audit.exported") == []
    (denied,) = _rows(backend, action="access.denied")
    assert denied["details"]["path"] == "/admin/audit.csv"


def test_bad_export_parameters_are_422(backend):
    r = backend.get("/admin/audit.csv", role="admin", params={"from": "yesterday"})
    assert_error(r, 422, "invalid_request")
    assert _rows(backend, action="audit.exported") == []
