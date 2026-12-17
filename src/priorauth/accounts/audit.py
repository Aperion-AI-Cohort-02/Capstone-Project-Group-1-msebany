"""audit.record: the one way the app writes an audit row (Reviewer Accounts Guide ch. 9).

Why an allow-list of detail keys per action: an audit row lives for the life of the project
(decision D7), so it must never hold a password, a token, a note, a chat question or any
document text. Each action may carry only the small facts listed in DETAIL_KEYS; anything
else, or an unknown action, raises ValueError: a programming mistake that tests catch, never
something a user can trigger.

Where the row is written: pass a Connection to save it in the caller's transaction (an admin
change and its row succeed or fail together), or a Database for a row of its own. Callers
that must never fail because of the audit (access.denied, case events) wrap the call and log
the exception type.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy.engine import Connection

from priorauth.storage.accounts import add_audit_event

if TYPE_CHECKING:
    from starlette.requests import Request

CLIENT_IP_HEADER = "X-Client-IP"  # set by the Next.js proxy from Vercel's x-forwarded-for
MAX_USER_AGENT = 200

# action -> the detail keys it may carry. The guide's list (ch. 9) plus the accounts CLI's
# user.imported and user.created (ACC-03).
DETAIL_KEYS: dict[str, frozenset[str]] = {
    # sign-in
    "auth.login_succeeded": frozenset(),
    "auth.login_failed": frozenset({"reason"}),
    "auth.locked": frozenset({"minutes"}),
    "auth.session_revoked": frozenset({"reason"}),
    # passwords
    "auth.password_changed": frozenset(),
    "auth.password_reset_requested": frozenset({"ttl_minutes"}),
    "auth.password_reset_completed": frozenset(),
    # users (admin and CLI)
    "user.invited": frozenset({"role", "ttl_hours"}),
    "user.invite_resent": frozenset({"ttl_hours"}),
    "user.invite_accepted": frozenset(),
    "user.imported": frozenset({"role"}),
    "user.created": frozenset({"role"}),
    "user.role_changed": frozenset({"from", "to"}),
    "user.disabled": frozenset(),
    "user.enabled": frozenset(),
    "user.unlocked": frozenset(),
    "user.deleted": frozenset({"approvals"}),
    "user.profile_updated": frozenset({"fields"}),
    # cases (never notes, chat text or document text)
    "case.created": frozenset({"source", "documents"}),
    "case.run_started": frozenset(),
    "case.decided": frozenset({"decision"}),
    "case.chat_asked": frozenset(),
    "case.packet_downloaded": frozenset(),
    # access
    "access.denied": frozenset({"permission", "method", "path"}),
    "audit.exported": frozenset({"rows"}),
}


def _actor(actor: Any) -> tuple[str | None, str | None]:
    """(actor_id, actor_username) from a user (dict or object with id and username), a plain
    name such as "system:cli", or None (anonymous)."""
    if actor is None:
        return None, None
    if isinstance(actor, str):
        return None, actor
    if isinstance(actor, dict):
        return actor.get("id"), actor.get("username")
    return getattr(actor, "id", None), getattr(actor, "username", None)


def _client(request: Request | None) -> tuple[str | None, str | None]:
    if request is None:
        return None, None
    ip = (request.headers.get(CLIENT_IP_HEADER) or "").strip() or None
    agent = (request.headers.get("user-agent") or "").strip() or None
    return ip, agent[:MAX_USER_AGENT] if agent else None


def record(
    conn_or_db: Any,
    actor: Any,
    action: str,
    target_type: str | None,
    target_id: str | None,
    target_label: str | None,
    outcome: str,
    request: Request | None,
    **details: Any,
) -> int:
    """Append one audit row and return its id. conn_or_db: a Connection (the caller's
    transaction) or a Database (its own transaction)."""
    allowed = DETAIL_KEYS.get(action)
    if allowed is None:
        raise ValueError("unknown audit action")
    extra = set(details) - allowed
    if extra:
        raise ValueError(f"detail keys not allowed for this action: {sorted(extra)}")
    actor_id, actor_username = _actor(actor)
    ip, agent = _client(request)
    values = dict(
        action=action,
        outcome=outcome,
        actor_id=actor_id,
        actor_username=actor_username,
        target_type=target_type,
        target_id=target_id,
        target_label=target_label,
        ip=ip,
        user_agent=agent,
        details=details,
    )
    if isinstance(conn_or_db, Connection):
        return add_audit_event(conn_or_db, **values)
    with conn_or_db.engine.begin() as conn:
        return add_audit_event(conn, **values)
