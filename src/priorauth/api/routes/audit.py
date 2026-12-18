"""GET /admin/audit and /admin/audit.csv: the audit log, newest first (Reviewer Accounts
Guide ch. 9, ACC-07 and ACC-14).

Read-only on purpose: the log is append-only (storage/accounts.py has add and list, nothing
else), so there is no route that changes or deletes a row. Admins only (audit:read).

Filters: from (inclusive) and to (exclusive) are ISO times; a time without a zone is read as
UTC. actor matches the actor's user id or username, target the target's id or label (any
letter case for names), user either of them (what a person did and what was done to their
account), action the exact action name. Paging: offset, limit (default 50, max 200).

The CSV has the same filters and at most MAX_CSV_ROWS rows, newest first. A cell that a
spreadsheet would read as a formula (it starts with = + - @, a tab or a carriage return) gets
a ' in front (CSV injection). Every export writes audit.exported with the row count, in the
same transaction that read the rows: if that row cannot be written, there is no export.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from priorauth.accounts import audit
from priorauth.api.deps import CurrentUser, accounts_db, require
from priorauth.api.errors import ApiError
from priorauth.api.models import AuditEvent, AuditEventList
from priorauth.storage.accounts import list_audit_events

router = APIRouter(tags=["audit"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
MAX_CSV_ROWS = 10_000
CSV_COLUMNS = (
    "time_utc",
    "actor",
    "actor_id",
    "action",
    "target_type",
    "target_id",
    "target",
    "outcome",
    "ip",
    "user_agent",
    "details",
)
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


def _text(value: str | None) -> str | None:
    return (value or "").strip() or None


@dataclass(frozen=True)
class AuditFilters:
    """The query parameters both endpoints share, as list_audit_events keyword arguments."""

    since: datetime | None
    until: datetime | None
    actor: str | None
    action: str | None
    target: str | None
    user: str | None


def audit_filters(
    from_: Annotated[datetime | None, Query(alias="from", description="Inclusive")] = None,
    to: Annotated[datetime | None, Query(description="Exclusive")] = None,
    actor: Annotated[str | None, Query(max_length=64, description="User id or username")] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    target: Annotated[str | None, Query(max_length=100, description="Id or label")] = None,
    user: Annotated[
        str | None,
        Query(max_length=64, description="User id or username, as the actor or the target"),
    ] = None,
) -> AuditFilters:
    return AuditFilters(
        since=_utc(from_),
        until=_utc(to),
        actor=_text(actor),
        action=_text(action),
        target=_text(target),
        user=_text(user),
    )


def _db(request: Request):
    db = accounts_db(request)
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    return db


@router.get(
    "/admin/audit",
    dependencies=[Depends(require("audit:read"))],
    response_model=AuditEventList,
    responses={503: {}},
)
def get_audit(
    request: Request,
    filters: Annotated[AuditFilters, Depends(audit_filters)],
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AuditEventList:
    with _db(request).engine.connect() as conn:
        rows, total = list_audit_events(conn, **vars(filters), offset=offset, limit=limit)
    return AuditEventList(
        items=[AuditEvent.model_validate(r) for r in rows],
        total=total,
        offset=offset,
        limit=limit,
    )


def safe_cell(value: Any) -> str:
    """A CSV cell that a spreadsheet shows as text, never runs as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(FORMULA_STARTS) else text


def _csv_details(row: dict[str, Any]) -> str:
    """Only the action's allow-listed keys (accounts/audit.DETAIL_KEYS), as compact JSON."""
    allowed = audit.DETAIL_KEYS.get(row["action"], frozenset())
    details = {k: v for k, v in (row.get("details") or {}).items() if k in allowed}
    return json.dumps(details, sort_keys=True, separators=(",", ":")) if details else ""


def _csv(rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)
    for row in rows:
        at = _utc(row["at"])
        writer.writerow(
            safe_cell(v)
            for v in (
                at.astimezone(UTC).isoformat().replace("+00:00", "Z") if at else "",
                row["actor_username"],
                row["actor_id"],
                row["action"],
                row["target_type"],
                row["target_id"],
                row["target_label"],
                row["outcome"],
                row["ip"],
                row["user_agent"],
                _csv_details(row),
            )
        )
    return out.getvalue()


@router.get(
    "/admin/audit.csv",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}, 503: {}},
)
def export_audit_csv(
    request: Request,
    user: Annotated[CurrentUser, Depends(require("audit:read"))],
    filters: Annotated[AuditFilters, Depends(audit_filters)],
) -> Response:
    """The filtered log as CSV (newest first, at most MAX_CSV_ROWS rows); writes
    audit.exported with the number of rows."""
    with _db(request).engine.begin() as conn:
        rows, _total = list_audit_events(conn, **vars(filters), offset=0, limit=MAX_CSV_ROWS)
        audit.record(
            conn, user, "audit.exported", None, None, None, "success", request, rows=len(rows)
        )
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return Response(
        content=_csv(rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="audit-{stamp}.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
