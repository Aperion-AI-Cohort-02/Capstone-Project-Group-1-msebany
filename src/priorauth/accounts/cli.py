"""Accounts command line: python -m priorauth.accounts <command>.

Why a command line: the first admin has to come from somewhere before any admin screen
exists, the demo logins move from DEMO_USERS into the users table once, and when every admin
is locked out someone with database access needs a way back in (break-glass). See the
Reviewer Accounts Guide, chapter 2.

    import-demo-users   DEMO_USERS -> one active reviewer each, bcrypt hash kept; existing
                        usernames are skipped, so running it twice is safe.
    create-admin        an invited admin and a one-time set-password link (INVITE_TTL_HOURS),
                        or with --password-prompt an active admin (password typed twice,
                        hidden; never a command-line argument, which would land in history).
    reset-link          a password-reset link (RESET_TTL_MINUTES) for an active user.
    unlock              clears failed_attempts and locked_until.

Every change and its audit row (actor "system:cli") are saved in one transaction. Output
never holds a password or a hash; the one-time link is the only secret printed, on purpose.
Malformed DEMO_USERS entries are skipped without printing them (they may hold a password
pasted by mistake). Needs DATABASE_URL. Exit codes: 0 done, 1 refused, 2 not configured.
"""

from __future__ import annotations

import argparse
import getpass
import re
import sys
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

from priorauth.accounts.passwords import check_password, hash_password
from priorauth.accounts.tokens import new_token
from priorauth.config import Settings
from priorauth.storage.accounts import (
    USERNAME_RE,
    add_audit_event,
    add_token,
    create_user,
    delete_tokens,
    get_user_by_email,
    get_user_by_username,
    update_user,
    utcnow,
)

ACTOR = "system:cli"
BCRYPT_RE = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")  # as lib/auth/demo-users.ts

GetPass = Callable[[str], str]


class CliError(Exception):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


def parse_demo_users(raw: str | None) -> dict[str, str]:
    """username -> bcrypt hash, by the same rules as parseDemoUsers in the frontend: entries
    split on commas, "name:hash", the name as the username rule, the hash a full bcrypt hash.
    Malformed entries are skipped; a repeated name keeps its last hash."""
    users: dict[str, str] = {}
    for entry in (raw or "").split(","):
        trimmed = entry.strip()
        colon = trimmed.find(":")
        if colon <= 0:
            continue
        name, hashed = trimmed[:colon], trimmed[colon + 1 :]
        if USERNAME_RE.fullmatch(name) and BCRYPT_RE.fullmatch(hashed):
            users[name] = hashed
    return users


def _audit(conn: Connection, action: str, user: dict[str, Any], **details: Any) -> None:
    add_audit_event(
        conn,
        action=action,
        outcome="success",
        actor_username=ACTOR,
        target_type="user",
        target_id=user["id"],
        target_label=user["username"],
        details=details,
    )


def _link(settings: Settings, page: str, token: str) -> str:
    return f"{settings.app_base_url}/{page}#t={token}"


def _ask_password(ask: GetPass, username: str, display_name: str, settings: Settings) -> str:
    first = ask("New password: ")
    if ask("Repeat password: ") != first:
        raise CliError("the passwords do not match")
    reason = check_password(first, username, display_name, settings=settings)
    if reason:
        raise CliError(f"password refused: {reason}")
    return first


# --- commands ---------------------------------------------------------------------------


def _import_demo_users(db, args, settings: Settings, ask: GetPass) -> int:
    if settings.demo_users is None:
        raise CliError("DEMO_USERS is not set (export it in this shell for the import)", 2)
    entries = parse_demo_users(settings.demo_users.get_secret_value())
    imported, skipped = [], []
    with db.engine.begin() as conn:
        for name, hashed in entries.items():
            if get_user_by_username(conn, name):
                skipped.append(name)
                continue
            user = create_user(
                conn,
                username=name,
                display_name=name,
                role="reviewer",
                status="active",
                password_hash=hashed,
            )
            _audit(conn, "user.imported", user, role="reviewer")
            imported.append(name)
    print(f"imported: {', '.join(imported) or 'none'}; skipped: {', '.join(skipped) or 'none'}")
    return 0


def _create_admin(db, args, settings: Settings, ask: GetPass) -> int:
    username, display_name, email = args.username, args.display_name, args.email
    if not USERNAME_RE.fullmatch(username):
        raise CliError("username: 1-64 letters, digits, '.', '_' or '-'")
    with db.engine.connect() as conn:  # refuse before asking for a password
        if get_user_by_username(conn, username):
            raise CliError("that username already exists")
        if email and get_user_by_email(conn, email):
            raise CliError("that email is already in use")
    password = (
        _ask_password(ask, username, display_name, settings) if args.password_prompt else None
    )
    try:
        with db.engine.begin() as conn:
            if password is not None:
                user = create_user(
                    conn,
                    username=username,
                    display_name=display_name,
                    email=email,
                    role="admin",
                    status="active",
                    password_hash=hash_password(password),
                )
                update_user(conn, user["id"], password_changed_at=utcnow())
                _audit(conn, "user.created", user, role="admin")
                message = f"created active admin {username}"
            else:
                user = create_user(
                    conn,
                    username=username,
                    display_name=display_name,
                    email=email,
                    role="admin",
                    status="invited",
                )
                token, token_hash = new_token()
                expires = utcnow() + timedelta(hours=settings.invite_ttl_hours)
                add_token(
                    conn,
                    user_id=user["id"],
                    purpose="invite",
                    token_hash=token_hash,
                    expires_at=expires,
                )
                _audit(
                    conn, "user.invited", user, role="admin", ttl_hours=settings.invite_ttl_hours
                )
                message = (
                    f"invited admin {username}. Set-password link (works once, until "
                    f"{expires:%Y-%m-%d %H:%M} UTC):\n{_link(settings, 'invite', token)}"
                )
    except IntegrityError:  # created by someone else since the check above
        raise CliError("that username or email already exists") from None
    except ValueError as exc:  # storage messages never echo the value
        raise CliError(str(exc)) from None
    print(message)
    return 0


def _reset_link(db, args, settings: Settings, ask: GetPass) -> int:
    with db.engine.begin() as conn:
        user = get_user_by_username(conn, args.username)
        if user is None or user["status"] != "active":
            raise CliError("no active user with that username")
        delete_tokens(conn, user["id"], "reset")  # older reset links stop working
        token, token_hash = new_token()
        expires = utcnow() + timedelta(minutes=settings.reset_ttl_minutes)
        add_token(
            conn, user_id=user["id"], purpose="reset", token_hash=token_hash, expires_at=expires
        )
        _audit(conn, "auth.password_reset_requested", user, ttl_minutes=settings.reset_ttl_minutes)
    print(
        f"reset link for {user['username']} (works once, until {expires:%Y-%m-%d %H:%M} UTC):\n"
        f"{_link(settings, 'reset-password', token)}"
    )
    return 0


def _unlock(db, args, settings: Settings, ask: GetPass) -> int:
    with db.engine.begin() as conn:
        user = get_user_by_username(conn, args.username)
        if user is None:
            raise CliError("no user with that username")
        update_user(conn, user["id"], failed_attempts=0, locked_until=None)
        _audit(conn, "user.unlocked", user)
    print(f"unlocked {user['username']}")
    return 0


# --- entry point ------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m priorauth.accounts", description=__doc__.splitlines()[0]
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import-demo-users", help="DEMO_USERS -> active reviewers (idempotent)")
    p.set_defaults(run=_import_demo_users)

    p = sub.add_parser("create-admin", help="an invited admin and a set-password link")
    p.add_argument("--username", required=True)
    p.add_argument("--display-name", required=True)
    p.add_argument("--email")
    p.add_argument(
        "--password-prompt",
        action="store_true",
        help="type the password (hidden, twice) and create an active admin instead",
    )
    p.set_defaults(run=_create_admin)

    p = sub.add_parser("reset-link", help="a password-reset link for an active user")
    p.add_argument("--username", required=True)
    p.set_defaults(run=_reset_link)

    p = sub.add_parser("unlock", help="clear failed sign-in attempts and the lock")
    p.add_argument("--username", required=True)
    p.set_defaults(run=_unlock)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    settings: Settings | None = None,
    ask: GetPass = getpass.getpass,
) -> int:
    args = build_parser().parse_args(argv)
    s = settings or Settings()
    db = None
    try:
        from priorauth.storage import open_database

        db = open_database(s)
        if db is None:
            raise CliError("DATABASE_URL is not set: point it at the database to change", 2)
        return args.run(db, args, s, ask)
    except CliError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    finally:
        if db is not None:
            db.engine.dispose()
