"""Scan of the whole audit log after every account flow (guide ch. 14 checklist, ACC-16).

Each endpoint's own tests check its own rows. This one runs the account journeys one after
another (invite, resend, accept, wrong and right sign-in, forgot, reset, change password,
admin reset link, sign-out everywhere) and then reads every column of every audit row looking
for any secret the run used: passwords, raw tokens, token hashes, password hashes, the links
and the email addresses. Case notes and chat text are scanned by
test_audit.py::test_no_note_or_chat_text_reaches_the_audit_log.
"""

from __future__ import annotations

import json

from sqlalchemy import select, update

from priorauth.accounts.passwords import hash_password
from priorauth.storage.accounts import audit_events, auth_tokens, users

from .support import make_api

BASE = "https://app.example.org"
IP = {"X-Client-IP": "203.0.113.7"}
INVITE_PASSWORD = "lantern orchard pebble voyage"  # gitleaks:allow (test password)
WRONG_PASSWORD = "maple compass thunder ribbon"  # gitleaks:allow (test password)
RESET_PASSWORD = "harbor velvet cactus summit"  # gitleaks:allow (test password)
OLD_PASSWORD = "copper kettle harbor evening"  # gitleaks:allow (test password)
NEW_PASSWORD = "violet tractor sundial meadow"  # gitleaks:allow (test password)
CARLA_EMAIL = "carla.scan@example.org"
REVIEWER_EMAIL = "reviewer.scan@example.org"


def _token(url: str) -> str:
    return url.split("#t=", 1)[1].split()[0]


def _mails(api) -> list[dict]:
    folder = api.tmp_path / "cache" / "outbox"
    return [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]


def test_no_secret_from_any_account_flow_reaches_the_audit_log(tmp_path):
    api = make_api(tmp_path, auth_source="backend", email_mode="outbox", app_base_url=BASE)
    reviewer = api.users["reviewer"]
    with api.db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == reviewer["id"])
            .values(email=REVIEWER_EMAIL, password_hash=hash_password(OLD_PASSWORD))
        )
    links: list[str] = []

    # Invite, resend, accept.
    r = api.post(
        "/admin/users",
        role="admin",
        json={
            "username": "cscan",
            "display_name": "Carla Scan",
            "email": CARLA_EMAIL,
            "role": "reviewer",
        },
    )
    assert r.status_code == 201, r.text
    carla_id = r.json()["user"]["id"]
    links.append(r.json()["invite_url"])
    r = api.post(f"/admin/users/{carla_id}/invite", role="admin")
    assert r.status_code == 200, r.text
    links.append(r.json()["invite_url"])
    body = {"token": _token(links[-1]), "password": INVITE_PASSWORD}
    r = api.post("/internal/auth/invite/accept", json=body, headers=IP)
    assert r.status_code < 300, r.text

    # Sign-in: a wrong password, an unknown name typed as a password, then the right one.
    for username, password in [
        ("cscan", WRONG_PASSWORD),
        (NEW_PASSWORD, WRONG_PASSWORD),
        ("cscan", INVITE_PASSWORD),
    ]:
        api.post(
            "/internal/auth/login",
            json={"username": username, "password": password},
            headers=IP,
        )

    # Forgot and reset (by email address), then the reset link from an admin.
    r = api.post(
        "/internal/auth/password/forgot",
        json={"username_or_email": CARLA_EMAIL},
        headers=IP,
    )
    assert r.status_code == 202, r.text
    reset_mail = [m for m in _mails(api) if m["to"] == CARLA_EMAIL][-1]
    links.append(reset_mail["text"])
    body = {"token": _token(reset_mail["text"]), "password": RESET_PASSWORD}
    r = api.post("/internal/auth/password/reset", json=body, headers=IP)
    assert r.status_code < 300, r.text
    r = api.post(f"/admin/users/{carla_id}/password-reset", role="admin")
    assert r.status_code == 200, r.text
    links.append(r.json()["reset_url"])

    # The reviewer changes their own password, then an admin signs Carla out everywhere.
    r = api.post(
        "/me/password",
        role="reviewer",
        json={"current_password": OLD_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert r.status_code < 300, r.text
    r = api.post(f"/admin/users/{carla_id}/sign-out", role="admin")
    assert r.status_code == 200, r.text

    with api.db.engine.connect() as conn:
        rows = [dict(r._mapping) for r in conn.execute(select(audit_events))]
        token_hashes = [r.token_hash for r in conn.execute(select(auth_tokens))]
        password_hashes = [r.password_hash for r in conn.execute(select(users)) if r.password_hash]

    tokens = [_token(link) for link in links]
    secrets = {
        *(INVITE_PASSWORD, WRONG_PASSWORD, RESET_PASSWORD, OLD_PASSWORD, NEW_PASSWORD),
        *tokens,
        *token_hashes,
        *password_hashes,
        CARLA_EMAIL,
        REVIEWER_EMAIL,
        "#t=",
    }
    assert len(tokens) == 4 and token_hashes and len(password_hashes) >= 2
    actions = {row["action"] for row in rows}
    assert {
        "user.invited",
        "auth.login_failed",
        "auth.login_succeeded",
        "auth.session_revoked",
    } <= actions, actions
    for row in rows:
        text = json.dumps(row, default=str)
        for secret in secrets:
            assert secret not in text, (row["action"], "holds a secret")
