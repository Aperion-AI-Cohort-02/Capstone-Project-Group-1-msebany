"""The admin area's rules for accounts (Reviewer Accounts Guide ch. 4 and 5, ACC-09).

Why here and not in the route: the rules (last admin, no acting on yourself, allowed status
moves, soft delete) are business logic, and the parallel-demotion test drives these
functions directly against Postgres.

Every change and its audit row are written in ONE transaction (db.engine.begin()): if either
fails, neither is saved. Email goes out only after the commit, so a rolled-back invite never
sends a link; a failed send is logged by exception type and the admin still gets the link to
copy (decision D4).

Locking (Postgres; SQLite has one writer anyway): an action that can remove an active admin
(role change, disable, delete) first locks every active admin row, always in id order, then
the target row. Every action locks the target before reading its status. So two admins
demoting each other at the same moment queue up: the second sees one admin left and gets
409 last_admin instead of both winning (and never a deadlock).

Order of checks: 404 user_not_found, 409 cannot_change_self, 409 invalid_state,
409 last_admin. Nothing here returns or logs a password hash, a token hash or a token; the
only token that leaves is the one-time link in the result of invite / resend / reset.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from priorauth.accounts.audit import record
from priorauth.accounts.tokens import new_token
from priorauth.config import Settings
from priorauth.email import get_email_sender, invite_email, reset_email
from priorauth.storage.accounts import (
    add_token,
    auth_tokens,
    create_user,
    delete_tokens,
    get_user,
    get_user_by_email,
    get_user_by_username,
    list_users,
    update_user,
    users,
    utcnow,
)
from priorauth.storage.db import Database, approvals

logger = logging.getLogger(__name__)

LIVE = frozenset({"invited", "active", "disabled"})  # every status but the final "deleted"


class AdminError(Exception):
    """A refused admin action. status is the HTTP status the API returns, code the error
    code, message a sentence for the admin (never a hash, token or email address)."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LinkResult:
    """A user view plus the one-time link (shown once) and whether it was emailed."""

    user: dict[str, Any]
    url: str
    email_sent: bool


def _not_found() -> AdminError:
    return AdminError(404, "user_not_found", "No user with this id.")


def _invalid_state(message: str) -> AdminError:
    return AdminError(409, "invalid_state", message)


# --- reading -------------------------------------------------------------------------------


def _invite_expiries(conn: Connection, user_ids: Iterable[str]) -> dict[str, datetime]:
    """The newest unused invite link's expiry per user, in one query."""
    ids = list(user_ids)
    if not ids:
        return {}
    query = (
        select(auth_tokens.c.user_id, func.max(auth_tokens.c.expires_at))
        .where(
            auth_tokens.c.user_id.in_(ids),
            auth_tokens.c.purpose == "invite",
            auth_tokens.c.used_at.is_(None),
        )
        .group_by(auth_tokens.c.user_id)
    )
    # max() keeps the column's type (UTCDateTime), so the values come back aware UTC
    return {user_id: expires for user_id, expires in conn.execute(query)}


def view(row: dict[str, Any], invite_expires_at: datetime | None = None) -> dict[str, Any]:
    """The fields an admin may see (api.models.AdminUser): never password_hash, tokens or
    session_version."""
    locked_until = row["locked_until"]
    return {
        "id": row["id"],
        "username": row["username"],
        "display_name": row["display_name"],
        "email": row["email"],
        "role": row["role"],
        "status": row["status"],
        "created_at": row["created_at"],
        "created_by": row["created_by"],
        "last_login_at": row["last_login_at"],
        "password_changed_at": row["password_changed_at"],
        "failed_attempts": row["failed_attempts"],
        "locked_until": locked_until,
        "locked": locked_until is not None and locked_until > utcnow(),
        "invite_expires_at": invite_expires_at if row["status"] == "invited" else None,
        "deleted_at": row["deleted_at"],
    }


def _view(conn: Connection, user_id: str) -> dict[str, Any]:
    row = get_user(conn, user_id)
    if row is None:
        raise _not_found()
    return view(row, _invite_expiries(conn, [user_id]).get(user_id))


def list_page(
    db: Database,
    *,
    q: str | None,
    role: str | None,
    statuses: list[str] | None,
    sort: str,
    descending: bool,
    offset: int,
    limit: int,
) -> tuple[list[dict[str, Any]], int]:
    """One page of users (deleted ones only when statuses asks for them) and the total."""
    with db.engine.connect() as conn:
        rows, total = list_users(
            conn,
            q=q,
            role=role,
            status=statuses or None,
            sort=sort,
            descending=descending,
            offset=offset,
            limit=limit,
        )
        expiries = _invite_expiries(conn, [r["id"] for r in rows])
    return [view(r, expiries.get(r["id"])) for r in rows], total


def get_view(db: Database, user_id: str) -> dict[str, Any]:
    with db.engine.connect() as conn:
        return _view(conn, user_id)


# --- shared steps of a change ----------------------------------------------------------------


def _lock_admins(conn: Connection) -> int:
    """Lock every active admin row (id order: no deadlock between two admins) and count."""
    query = (
        select(users.c.id)
        .where(users.c.role == "admin", users.c.status == "active")
        .order_by(users.c.id)
        .with_for_update()
    )
    return len(conn.execute(query).all())


def _target(conn: Connection, user_id: str) -> dict[str, Any]:
    row = conn.execute(select(users).where(users.c.id == user_id).with_for_update()).first()
    if row is None:
        raise _not_found()
    return dict(row._mapping)


def _not_self(actor: Any, user: dict[str, Any], what: str) -> None:
    if actor.id is not None and actor.id == user["id"]:
        raise AdminError(
            409,
            "cannot_change_self",
            f"You cannot {what} your own account here. Use My account, or ask another admin.",
        )


def _live(user: dict[str, Any]) -> None:
    if user["status"] not in LIVE:
        raise _invalid_state("This account is deleted and cannot be changed.")


def _keeps_an_admin(user: dict[str, Any], active_admins: int) -> None:
    """Refuse when the change would leave no active admin (the target is one of them)."""
    if user["role"] == "admin" and user["status"] == "active" and active_admins <= 1:
        raise AdminError(
            409,
            "last_admin",
            "This is the last active admin. Make another user an admin first.",
        )


def _audit(conn: Connection, actor: Any, action: str, user: dict, request: Any, **details) -> None:
    record(conn, actor, action, "user", user["id"], user["username"], "success", request, **details)


def send_quietly(settings: Settings, to: str | None, email: Any) -> bool:
    """Send after the commit; never raises. Logs the exception type only (never the address
    or the link)."""
    if not to:
        return False
    try:
        return bool(get_email_sender(settings).send(to, email.subject, email.text, email.html))
    except Exception as exc:  # noqa: BLE001  the link is still shown to the admin
        logger.warning("account email not sent: %s", type(exc).__name__)
        return False


def account_link(settings: Settings, page: str, token: str) -> str:
    return f"{settings.app_base_url}/{page}#t={token}"


# --- the actions -----------------------------------------------------------------------------


def invite(
    db: Database,
    settings: Settings,
    actor: Any,
    *,
    username: str,
    display_name: str,
    email: str,
    role: str,
    request: Any = None,
) -> LinkResult:
    """Create an invited user (no password) and a one-time invite link (INVITE_TTL_HOURS)."""
    token, token_hash = new_token()
    expires = utcnow() + timedelta(hours=settings.invite_ttl_hours)
    try:
        with db.engine.begin() as conn:
            if get_user_by_username(conn, username) is not None:  # deleted ones too: reserved
                raise AdminError(409, "username_taken", "This username is taken.")
            if get_user_by_email(conn, email) is not None:
                raise AdminError(409, "email_taken", "Another account uses this email address.")
            user = create_user(
                conn,
                username=username,
                display_name=display_name,
                email=email,
                role=role,
                status="invited",
                created_by=actor.id,
            )
            add_token(
                conn,
                user_id=user["id"],
                purpose="invite",
                token_hash=token_hash,
                expires_at=expires,
                created_by=actor.id,
            )
            _audit(
                conn,
                actor,
                "user.invited",
                user,
                request,
                role=role,
                ttl_hours=settings.invite_ttl_hours,
            )
            result = _view(conn, user["id"])
    except IntegrityError:  # a parallel invite took the name or address first
        with db.engine.connect() as conn:
            if get_user_by_username(conn, username) is not None:
                raise AdminError(409, "username_taken", "This username is taken.") from None
        raise AdminError(409, "email_taken", "Another account uses this email address.") from None
    url = account_link(settings, "invite", token)
    inviter = getattr(actor, "display_name", None) or actor.username
    sent = send_quietly(
        settings,
        result["email"],
        invite_email(result["display_name"], result["username"], inviter, role, url, expires),
    )
    return LinkResult(result, url, sent)


def resend_invite(
    db: Database, settings: Settings, actor: Any, user_id: str, request: Any = None
) -> LinkResult:
    """A new invite link; every older invite link of this user stops working."""
    token, token_hash = new_token()
    expires = utcnow() + timedelta(hours=settings.invite_ttl_hours)
    with db.engine.begin() as conn:
        user = _target(conn, user_id)
        if user["status"] != "invited":
            raise _invalid_state("Only an invited user who has not joined yet gets a new invite.")
        delete_tokens(conn, user_id, "invite")
        add_token(
            conn,
            user_id=user_id,
            purpose="invite",
            token_hash=token_hash,
            expires_at=expires,
            created_by=actor.id,
        )
        _audit(
            conn, actor, "user.invite_resent", user, request, ttl_hours=settings.invite_ttl_hours
        )
        result = _view(conn, user_id)
    url = account_link(settings, "invite", token)
    inviter = getattr(actor, "display_name", None) or actor.username
    sent = send_quietly(
        settings,
        result["email"],
        invite_email(
            result["display_name"], result["username"], inviter, user["role"], url, expires
        ),
    )
    return LinkResult(result, url, sent)


def change_role(
    db: Database, actor: Any, user_id: str, role: str, request: Any = None
) -> dict[str, Any]:
    """New role; the person's sessions end so the next sign-in carries it. Same role: no-op."""
    with db.engine.begin() as conn:
        active_admins = _lock_admins(conn)
        user = _target(conn, user_id)
        _not_self(actor, user, "change the role of")
        _live(user)
        if user["role"] != role:
            if role != "admin":
                _keeps_an_admin(user, active_admins)
            update_user(conn, user_id, role=role, session_version=user["session_version"] + 1)
            _audit(
                conn,
                actor,
                "user.role_changed",
                user,
                request,
                **{"from": user["role"], "to": role},
            )
        return _view(conn, user_id)


def disable(db: Database, actor: Any, user_id: str, request: Any = None) -> dict[str, Any]:
    """active -> disabled; every session ends at its next API call."""
    with db.engine.begin() as conn:
        active_admins = _lock_admins(conn)
        user = _target(conn, user_id)
        _not_self(actor, user, "disable")
        if user["status"] != "active":
            raise _invalid_state("Only an active account can be disabled.")
        _keeps_an_admin(user, active_admins)
        update_user(conn, user_id, status="disabled", session_version=user["session_version"] + 1)
        _audit(conn, actor, "user.disabled", user, request)
        return _view(conn, user_id)


def enable(db: Database, actor: Any, user_id: str, request: Any = None) -> dict[str, Any]:
    """disabled -> active. The person signs in again (disable already ended their sessions)."""
    with db.engine.begin() as conn:
        user = _target(conn, user_id)
        if user["status"] != "disabled":
            raise _invalid_state("Only a disabled account can be enabled.")
        update_user(conn, user_id, status="active")
        _audit(conn, actor, "user.enabled", user, request)
        return _view(conn, user_id)


def unlock(db: Database, actor: Any, user_id: str, request: Any = None) -> dict[str, Any]:
    """Clear failed sign-ins and the lock."""
    with db.engine.begin() as conn:
        user = _target(conn, user_id)
        _live(user)
        update_user(conn, user_id, failed_attempts=0, locked_until=None)
        _audit(conn, actor, "user.unlocked", user, request)
        return _view(conn, user_id)


def password_reset(
    db: Database, settings: Settings, actor: Any, user_id: str, request: Any = None
) -> LinkResult:
    """A one-time reset link (RESET_TTL_MINUTES) for an active user; older reset links stop
    working. The admin never sees or sets the password (the person chooses it)."""
    token, token_hash = new_token()
    expires = utcnow() + timedelta(minutes=settings.reset_ttl_minutes)
    with db.engine.begin() as conn:
        user = _target(conn, user_id)
        if user["status"] != "active":
            raise _invalid_state(
                "Only an active account gets a reset link. Resend the invite to an invited user "
                "or enable a disabled one first."
            )
        delete_tokens(conn, user_id, "reset")
        add_token(
            conn,
            user_id=user_id,
            purpose="reset",
            token_hash=token_hash,
            expires_at=expires,
            created_by=actor.id,
        )
        _audit(
            conn,
            actor,
            "auth.password_reset_requested",
            user,
            request,
            ttl_minutes=settings.reset_ttl_minutes,
        )
        result = _view(conn, user_id)
    url = account_link(settings, "reset-password", token)
    sent = send_quietly(
        settings, result["email"], reset_email(result["display_name"], url, expires)
    )
    return LinkResult(result, url, sent)


def sign_out(db: Database, actor: Any, user_id: str, request: Any = None) -> dict[str, Any]:
    """End every session of the person (session version + 1)."""
    with db.engine.begin() as conn:
        user = _target(conn, user_id)
        _not_self(actor, user, "sign out")
        _live(user)
        update_user(conn, user_id, session_version=user["session_version"] + 1)
        _audit(conn, actor, "auth.session_revoked", user, request, reason="admin")
        return _view(conn, user_id)


def delete(
    db: Database, actor: Any, user_id: str, confirm_username: str, request: Any = None
) -> dict[str, Any]:
    """Soft delete (guide ch. 5): closed for good, but the record of who did what stays.

    status deleted + deleted_at/by; session version + 1; password hash and email emptied;
    every invite and reset token deleted. Kept: id, username (reserved for ever), display
    name, role, dates; approvals, chat and packets are not touched."""
    with db.engine.begin() as conn:
        active_admins = _lock_admins(conn)
        user = _target(conn, user_id)
        if confirm_username != user["username"]:
            raise AdminError(
                422, "confirm_mismatch", "Type the username exactly to confirm the delete."
            )
        _not_self(actor, user, "delete")
        _live(user)
        _keeps_an_admin(user, active_admins)
        update_user(
            conn,
            user_id,
            status="deleted",
            deleted_at=utcnow(),
            deleted_by=actor.id,
            session_version=user["session_version"] + 1,
            password_hash=None,
            email=None,
            failed_attempts=0,
            locked_until=None,
        )
        delete_tokens(conn, user_id)
        count = conn.execute(
            select(func.count())
            .select_from(approvals)
            .where(approvals.c.reviewer == user["username"])
        ).scalar()
        _audit(conn, actor, "user.deleted", user, request, approvals=int(count or 0))
        return _view(conn, user_id)
