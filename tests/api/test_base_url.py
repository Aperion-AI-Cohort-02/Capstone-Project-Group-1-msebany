"""Emailed links use APP_BASE_URL, never the request's Host (guide ch. 14 checklist, ACC-16).

A forged Host or X-Forwarded-Host must not move an invite or reset link to another site: the
token would then reach whoever runs that site. Every link-making endpoint is checked, both in
the response (admin endpoints return the link) and in the email.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import update

from priorauth.accounts.passwords import hash_password
from priorauth.storage.accounts import users

from .support import make_api

BASE = "https://app.example.org"
EVIL = "evil.example.net"
FORGED = {
    "Host": EVIL,
    "X-Forwarded-Host": EVIL,
    "X-Forwarded-Proto": "http",
    "Forwarded": f"host={EVIL};proto=http",
    "Origin": f"https://{EVIL}",
    "Referer": f"https://{EVIL}/admin",
}
CARLA = {
    "username": "cnew",
    "display_name": "Carla New",
    "email": "carla@example.org",
    "role": "reviewer",
}


@pytest.fixture
def api(tmp_path):
    return make_api(tmp_path, auth_source="backend", email_mode="outbox", app_base_url=BASE)


def _mails(api) -> list[dict]:
    folder = api.tmp_path / "cache" / "outbox"
    return [json.loads(p.read_text("utf-8")) for p in sorted(folder.glob("*.json"))]


def _assert_only_base(api, *urls: str) -> None:
    for url in urls:
        assert url.startswith(f"{BASE}/"), url
    mails = _mails(api)
    assert mails
    for mail in mails:
        assert EVIL not in json.dumps(mail)
        assert f"{BASE}/" in mail["text"]


def test_invite_and_resend_links_ignore_a_forged_host(api):
    r = api.post("/admin/users", role="admin", json=CARLA, headers=FORGED)
    assert r.status_code == 201, r.text
    first = r.json()["invite_url"]
    user_id = r.json()["user"]["id"]
    r = api.post(f"/admin/users/{user_id}/invite", role="admin", headers=FORGED)
    assert r.status_code == 200, r.text
    _assert_only_base(api, first, r.json()["invite_url"])
    assert first.startswith(f"{BASE}/invite#t=")


def test_admin_reset_link_ignores_a_forged_host(api):
    target = api.users["reviewer"]["id"]
    r = api.post(f"/admin/users/{target}/password-reset", role="admin", headers=FORGED)
    assert r.status_code == 200, r.text
    url = r.json()["reset_url"]
    assert url.startswith(f"{BASE}/reset-password#t=")
    assert EVIL not in url


def test_forgot_password_link_ignores_a_forged_host(api):
    user_id = api.users["reviewer"]["id"]
    with api.db.engine.begin() as conn:
        conn.execute(
            update(users)
            .where(users.c.id == user_id)
            .values(
                email="reviewer@example.org",
                password_hash=hash_password("copper kettle harbor evening"),  # gitleaks:allow
            )
        )
    r = api.post(
        "/internal/auth/password/forgot",
        json={"username_or_email": "reviewer@example.org"},
        headers={**FORGED, "X-Client-IP": "203.0.113.7"},
    )
    assert r.status_code == 202, r.text
    (mail,) = _mails(api)
    assert f"{BASE}/reset-password#t=" in mail["text"]
    _assert_only_base(api)
