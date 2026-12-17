"""Sign-in endpoints for the Next.js server (Reviewer Accounts Guide ch. 2 and 7).

Server to server only: X-API-Key is required (main.py), the browser proxy refuses the
"internal" path segment, and nobody is signed in yet, so there is no current_user and no
require() (the route inventory test exempts /internal/*).

POST /internal/auth/login. Rules that keep it safe:
- No user enumeration: unknown username, wrong password, invited, disabled, deleted and
  locked all get the SAME 401 body, byte for byte.
- Same time for every failure: exactly one password check per attempt, against the stored
  hash or (no usable hash) a dummy one; a locked account is still checked. Hashing runs in
  a worker thread (asyncio.to_thread), never on the event loop.
- Lockout: lockout_threshold wrong passwords in a row lock the account for lockout_minutes
  (auth.locked). The first attempt after a lock runs out starts a fresh count; otherwise one
  more wrong password would lock it again at once. A correct password while locked fails.
- Rate limit per address (X-Client-IP): slows guessing across many usernames, which the
  per-account lockout cannot. In memory per instance; the lockout is exact (database).
- Audit: auth.login_succeeded, auth.login_failed {reason}, auth.locked {minutes}. A failure
  names the target only when the account exists; a typed unknown username is never stored
  or logged. Nothing here logs a password, a hash or a username.
- A correct password with a legacy bcrypt (or outdated Argon2) hash is re-hashed to
  Argon2id ("rehash on login").

POST /internal/auth/session: Auth.js re-checks a session every 5 minutes (decision D8).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update

from priorauth.accounts.audit import record
from priorauth.accounts.passwords import MAX_LENGTH, hash_password, verify_password
from priorauth.api import limits
from priorauth.api.deps import _session_ended, accounts_db, settings_dep
from priorauth.api.errors import ApiError
from priorauth.api.limits import client_ip_key, limiter
from priorauth.config import Settings
from priorauth.storage.accounts import get_user, get_user_by_username, users, utcnow
from priorauth.storage.db import Database

router = APIRouter(prefix="/internal/auth", tags=["internal-auth"])

INVALID_CREDENTIALS = (
    "Username or password is incorrect, or the account is locked for a while. "
    "Try again later or reset your password."
)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=MAX_LENGTH)


class LoginResponse(BaseModel):
    id: str
    username: str
    display_name: str
    role: str
    session_version: int


class SessionRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=32)
    session_version: int = Field(ge=1)


class SessionResponse(BaseModel):
    role: str
    display_name: str
    username: str


def _now() -> datetime:
    """The clock (tests patch it to move past a lock)."""
    return utcnow()


def _db(request: Request) -> Database:
    db = accounts_db(request)
    if db is None:
        raise ApiError(503, "database_not_configured", "DATABASE_URL is not set.")
    return db


def _invalid() -> ApiError:
    return ApiError(401, "invalid_credentials", INVALID_CREDENTIALS)


def _failed(
    db: Database, user: dict | None, reason: str, request: Request, conn: Any = None
) -> None:
    target = ("user", user["id"], user["username"]) if user else (None, None, None)
    record(conn or db, None, "auth.login_failed", *target, "failure", request, reason=reason)


def _wrong_password(
    db: Database, settings: Settings, user: dict, now: datetime, request: Request
) -> None:
    """Count a wrong password (atomic +1), lock at the threshold, audit, one transaction."""
    lock_expired = user["locked_until"] is not None and user["locked_until"] <= now
    attempts = 1 if lock_expired else users.c.failed_attempts + 1
    with db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == user["id"])
            .values(failed_attempts=attempts, locked_until=None, updated_at=now)
        )
        count = conn.execute(
            select(users.c.failed_attempts).where(users.c.id == user["id"])
        ).scalar_one()
        _failed(db, user, "wrong_password", request, conn)
        if count >= settings.lockout_threshold:
            conn.execute(
                update(users)
                .where(users.c.id == user["id"])
                .values(
                    locked_until=now + timedelta(minutes=settings.lockout_minutes),
                    updated_at=now,
                )
            )
            record(
                conn,
                None,
                "auth.locked",
                "user",
                user["id"],
                user["username"],
                "success",
                request,
                minutes=settings.lockout_minutes,
            )


def _succeeded(
    db: Database, user: dict, password: str, needs_rehash: bool, now: datetime, request: Request
) -> dict | None:
    """Record the sign-in, or None when the account changed since it was read (disabled,
    locked by a parallel attempt, or a new password): then it is a failure like any other."""
    new_hash = hash_password(password) if needs_rehash else None  # slow: outside the transaction
    values: dict[str, Any] = dict(
        failed_attempts=0, locked_until=None, last_login_at=now, updated_at=now
    )
    if new_hash is not None:
        values["password_hash"] = new_hash
    with db.engine.begin() as conn:
        changed = conn.execute(
            update(users)
            .where(
                users.c.id == user["id"],
                users.c.status == "active",
                users.c.password_hash == user["password_hash"],
                or_(users.c.locked_until.is_(None), users.c.locked_until <= now),
            )
            .values(**values)
        )
        if changed.rowcount != 1:
            _failed(db, user, "account_changed", request, conn)
            return None
        record(
            conn,
            user,
            "auth.login_succeeded",
            "user",
            user["id"],
            user["username"],
            "success",
            request,
        )
        fresh = get_user(conn, user["id"])
    assert fresh is not None
    return fresh


def _login(
    db: Database, settings: Settings, request: Request, username: str, password: str
) -> dict | None:
    """The signed-in user's row, or None for every kind of failure. Runs in a worker thread."""
    with db.engine.connect() as conn:
        user = get_user_by_username(conn, username.strip())
    # Exactly one check per attempt, whatever happens next (no usable hash: a dummy one).
    ok, needs_rehash = verify_password(user["password_hash"] if user else None, password)
    now = _now()
    if user is None:
        _failed(db, None, "unknown_user", request)
        return None
    if user["status"] != "active":
        _failed(db, user, "not_active", request)
        return None
    if user["locked_until"] is not None and user["locked_until"] > now:
        _failed(db, user, "locked", request)
        return None
    if not ok:
        _wrong_password(db, settings, user, now, request)
        return None
    return _succeeded(db, user, password, needs_rehash, now, request)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Check a username and password (Next.js server only)",
    responses={401: {"description": "invalid_credentials, the same body for every failure"}},
)
@limiter.limit(limits.LOGIN, key_func=client_ip_key)
async def login(
    request: Request,
    body: LoginRequest,
    settings: Annotated[Settings, Depends(settings_dep)],
) -> LoginResponse:
    db = _db(request)
    user = await asyncio.to_thread(_login, db, settings, request, body.username, body.password)
    if user is None:
        raise _invalid()
    return LoginResponse(
        id=user["id"],
        username=user["username"],
        display_name=user["display_name"],
        role=user["role"],
        session_version=user["session_version"],
    )


@router.post(
    "/session",
    response_model=SessionResponse,
    summary="Re-check a signed-in session (Next.js server only)",
    responses={401: {"description": "session_revoked"}},
)
def check_session(request: Request, body: SessionRequest) -> SessionResponse:
    db = _db(request)
    with db.engine.connect() as conn:
        user = get_user(conn, body.user_id)
    if (
        user is None
        or user["status"] != "active"
        or user["session_version"] != body.session_version
    ):
        raise _session_ended()  # the same body as an ended session on any API call
    return SessionResponse(
        role=user["role"], display_name=user["display_name"], username=user["username"]
    )
