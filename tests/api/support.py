"""Helpers for the HTTP API tests (fixtures are in conftest.py).

An app with a known API key, a tmp LocalStorage, in-memory SQLite and a rules-only graph
(memory checkpointer) whose intake returns case_001's oracle facts, so a stored copy of
case_001 (which has no gold files) runs offline in a second. Requests go through
httpx.AsyncClient on the ASGI app, driven by asyncio.run (no async test plugin needed).

By default AUTH_SOURCE=demo (the caller is X-Reviewer, a reviewer). make_api(...,
auth_source="backend") seeds an admin, a reviewer and a viewer, and api.get(...,
role="viewer") sends that user's identity headers.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("slowapi")
pytest.importorskip("langgraph")
pytest.importorskip("sqlalchemy")
httpx = pytest.importorskip("httpx")

from priorauth.agents.graph import build_graph, make_checkpointer
from priorauth.api.deps import Runtime
from priorauth.api.main import create_app
from priorauth.api.routes import cases as case_routes
from priorauth.config import Settings
from priorauth.intake.oracle import oracle_intake
from priorauth.service.cases import work_dir
from priorauth.service.uploads import create_sample_case
from priorauth.storage import LocalStorage
from priorauth.storage.accounts import create_user
from priorauth.storage.db import Database

ROOT = Path(__file__).resolve().parents[2]
CASE_001 = ROOT / "data" / "cases" / "case_001"
KEY = "test-api-key-0123456789"  # gitleaks:allow (fake test key)
REVIEWER = "Dana Reviewer"
ORIGIN = "https://priorauth.example"
ROLES = ("admin", "reviewer", "viewer")


def case_001_facts(_case_dir):
    return oracle_intake(CASE_001 / "documents")


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for chunk in text.strip().split("\n\n"):
        if not chunk:
            continue
        fields = dict(line.split(": ", 1) for line in chunk.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


@dataclass
class Api:
    app: Any
    runtime: Runtime
    storage: LocalStorage
    db: Database
    tmp_path: Path
    users: dict[str, dict] = field(default_factory=dict)  # role -> seeded user (backend mode)

    def client(self) -> httpx.AsyncClient:
        transport = httpx.ASGITransport(app=self.app, raise_app_exceptions=False)
        return httpx.AsyncClient(transport=transport, base_url="http://testserver")

    @staticmethod
    def headers(key: str | None, reviewer: str | None, extra: dict | None) -> dict:
        h = {}
        if key is not None:
            h["X-API-Key"] = key
        if reviewer is not None:
            h["X-Reviewer"] = reviewer
        return {**h, **(extra or {})}

    async def arequest(
        self,
        method: str,
        path: str,
        *,
        key: str | None = KEY,
        reviewer: str | None = None,
        headers: dict | None = None,
        role: str | None = None,
        **kw,
    ) -> httpx.Response:
        if role is not None:  # the identity headers the Next.js proxy sets for this user
            user = self.users[role]
            identity = {"X-User-Id": user["id"], "X-Session-Version": str(user["session_version"])}
            headers = {**identity, **(headers or {})}
            reviewer = user["username"] if reviewer is None else reviewer
        async with self.client() as c:
            return await c.request(method, path, headers=self.headers(key, reviewer, headers), **kw)

    def request(self, method: str, path: str, **kw) -> httpx.Response:
        return asyncio.run(self.arequest(method, path, **kw))

    def get(self, path: str, **kw) -> httpx.Response:
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw) -> httpx.Response:
        return self.request("POST", path, **kw)

    # --- scenario helpers --------------------------------------------------------------

    def new_case(self) -> str:
        """A stored copy of case_001's documents (as POST /cases with sample_case makes)."""
        return create_sample_case(
            "case_001", as_of=None, storage=self.storage, db=self.db, samples_dir=CASE_001.parent
        )

    def run(self, case_id: str) -> list[tuple[str, dict]]:
        r = self.post(f"/cases/{case_id}/runs")
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("text/event-stream")
        return parse_sse(r.text)

    def decide(self, case_id: str, decision: str, note: str | None = None) -> httpx.Response:
        body: dict = {"decision": decision}
        if note is not None:
            body["note"] = note
        return self.post(f"/cases/{case_id}/approval", json=body, reviewer=REVIEWER)


def seed_users(db: Database) -> dict[str, dict]:
    """One active user per role: admin1, reviewer1, viewer1."""
    with db.engine.begin() as conn:
        return {
            role: create_user(
                conn,
                username=f"{role}1",
                display_name=f"Test {role.title()}",
                role=role,
                status="active",
            )
            for role in ROLES
        }


def make_api(tmp_path: Path, intake_fn: Callable = case_001_facts, **settings: Any) -> Api:
    storage = LocalStorage(tmp_path / "runs", tmp_path / "cases")
    db = Database("sqlite://")
    db.create_all()
    checkpointer = make_checkpointer("memory")
    graph = build_graph(
        intake_fn=intake_fn, checkpointer=checkpointer, storage=storage, db=db, use_gemini=False
    )
    runtime = Runtime(graph, storage, db, work_dir(tmp_path / "cache"), checkpointer)
    s = Settings(
        _env_file=None,
        backend_api_key=KEY,
        allowed_origins=[ORIGIN],
        cache_dir=tmp_path / "cache",
        **settings,
    )
    app = create_app(s, runtime)
    app.dependency_overrides[case_routes.storage_dep] = lambda: storage
    app.dependency_overrides[case_routes.database_dep] = lambda: db
    users = seed_users(db) if s.auth_source == "backend" else {}
    return Api(app, runtime, storage, db, tmp_path, users)


def assert_error(r: httpx.Response, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code and body["error"]["message"]
    assert "Traceback" not in r.text
    return body["error"]
