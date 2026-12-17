"""GET /admin/audit: the audit log, newest first (Reviewer Accounts Guide ch. 9).

Read-only on purpose: the log is append-only (storage/accounts.py has add and list, nothing
else), so there is no route that changes or deletes a row. Admins only (audit:read).

Filters: from (inclusive) and to (exclusive) are ISO times; a time without a zone is read as
UTC. actor matches the actor's user id or username, target the target's id or label (any
letter case for names), action the exact action name. Paging: offset, limit (default 50,
max 200).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from priorauth.api.deps import accounts_db, require
from priorauth.api.errors import ApiError
from priorauth.api.models import AuditEvent, AuditEventList
from priorauth.storage.accounts import list_audit_events

router = APIRouter(tags=["audit"])

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def _utc(value: datetime | None) -> datetime | None:
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


@router.get(
    "/admin/audit",
    dependencies=[Depends(require("audit:read"))],
    response_model=AuditEventList,
    responses={503: {}},
)
def get_audit(
    request: Request,
    from_: Annotated[datetime | None, Query(alias="from", description="Inclusive")] = None,
    to: Annotated[datetime | None, Query(description="Exclusive")] = None,
    actor: Annotated[str | None, Query(max_length=64, description="User id or username")] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    target: Annotated[str | None, Query(max_length=100, description="Id or label")] = None,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
) -> AuditEventList:
    db = accounts_db(request)
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    with db.engine.connect() as conn:
        rows, total = list_audit_events(
            conn,
            since=_utc(from_),
            until=_utc(to),
            actor=(actor or "").strip() or None,
            action=(action or "").strip() or None,
            target=(target or "").strip() or None,
            offset=offset,
            limit=limit,
        )
    return AuditEventList(
        items=[AuditEvent.model_validate(r) for r in rows],
        total=total,
        offset=offset,
        limit=limit,
    )
