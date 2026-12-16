"""FastAPI dependencies: settings, the API key, the reviewer, storage and the run runtime.

Why here: every route needs the same few things, and tests swap them in one place
(create_app(settings=..., runtime=...) or app.dependency_overrides).

- The API key (X-API-Key) is compared in constant time. Without BACKEND_API_KEY the API
  refuses every protected route (503): it never runs open by accident.
- The reviewer comes from the X-Reviewer header, which the Next.js proxy fills from the
  login session; never from a request body (guide ch. 13).
- Runtime holds the process's one compiled graph and its checkpointer, built on first use
  (make_checkpointer runs .setup() once), plus storage and the metadata database.
"""

from __future__ import annotations

import hmac
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader

from priorauth.api.errors import ApiError
from priorauth.config import Settings, get_settings
from priorauth.service.cases import work_dir
from priorauth.service.uploads import BlobUrlFetcher, Fetcher
from priorauth.storage import Storage, get_storage, open_database
from priorauth.storage.db import Database

API_KEY_HEADER = "X-API-Key"
REVIEWER_HEADER = "X-Reviewer"
MAX_REVIEWER_LEN = 255

_api_key = APIKeyHeader(name=API_KEY_HEADER, auto_error=False, description="BACKEND_API_KEY")


def settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def require_api_key(
    settings: Annotated[Settings, Depends(settings_dep)],
    key: Annotated[str | None, Depends(_api_key)],
) -> None:
    expected = settings.backend_api_key.get_secret_value() if settings.backend_api_key else ""
    if not expected:
        raise ApiError(503, "api_key_not_configured", "BACKEND_API_KEY is not set.")
    if not key:
        raise ApiError(401, "missing_api_key", f"The {API_KEY_HEADER} header is required.")
    if not hmac.compare_digest(key.encode(), expected.encode()):
        raise ApiError(401, "invalid_api_key", f"The {API_KEY_HEADER} header is not valid.")


def reviewer_dep(request: Request) -> str:
    reviewer = (request.headers.get(REVIEWER_HEADER) or "").strip()
    if not reviewer or len(reviewer) > MAX_REVIEWER_LEN:
        raise ApiError(
            422,
            "reviewer_required",
            f"The {REVIEWER_HEADER} header (the signed-in reviewer) is required.",
        )
    return reviewer


def storage_dep() -> Storage:
    return get_storage()


def fetcher_dep() -> Fetcher:
    return BlobUrlFetcher(get_settings().blob_read_write_token)


# ---------------------------------------------------------------------------
# The run runtime
# ---------------------------------------------------------------------------


@dataclass
class Runtime:
    graph: Any
    storage: Storage
    db: Database
    work_dir: Path
    checkpointer: Any = None


def build_runtime(settings: Settings) -> Runtime:
    """The production runtime: configured storage, DATABASE_URL, the persistent saver."""
    from priorauth.agents.graph import build_graph, make_checkpointer

    db = open_database(settings)
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    storage = get_storage(settings)
    checkpointer = make_checkpointer()
    graph = build_graph(checkpointer=checkpointer, storage=storage, db=db)
    return Runtime(graph, storage, db, work_dir(settings.cache_dir), checkpointer)


_build_lock = threading.Lock()


def runtime_dep(request: Request) -> Runtime:
    state = request.app.state
    if state.runtime is None:
        with _build_lock:
            if state.runtime is None:
                state.runtime = build_runtime(state.settings)
    return state.runtime


def case_row_dep(case_id: str, runtime: Annotated[Runtime, Depends(runtime_dep)]) -> dict:
    """The case's database row; 404 for an unknown (or malformed) case id."""
    row = runtime.db.get_case(case_id)
    if row is None:
        raise ApiError(404, "case_not_found", "No case with this id.")
    return row
