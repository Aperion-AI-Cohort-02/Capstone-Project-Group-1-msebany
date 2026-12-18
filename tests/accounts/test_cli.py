"""python -m priorauth.accounts: import, create-admin, reset-link, unlock (SQLite file)."""

import hashlib

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("argon2")
pytest.importorskip("bcrypt")

import bcrypt
from pydantic import SecretStr
from sqlalchemy import select

from priorauth.accounts.cli import main, parse_demo_users
from priorauth.accounts.passwords import verify_password
from priorauth.config import Settings
from priorauth.storage.accounts import (
    add_token,
    audit_events,
    auth_tokens,
    find_token_by_hash,
    get_user_by_username,
    list_audit_events,
    update_user,
    utcnow,
)
from priorauth.storage.db import Database, metadata

GOOD = "correct horse battery staple"


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=4)).decode()


H1, H2, H3 = _hash("one password"), _hash("two password"), _hash("three password")


@pytest.fixture
def url(tmp_path):
    return f"sqlite:///{(tmp_path / 'accounts.db').as_posix()}"


def _settings(url, **kw) -> Settings:
    kw.setdefault("offline", True)
    return Settings(_env_file=None, database_url=SecretStr(url), **kw)


def run(url, *argv, ask=None, **settings):
    return main(list(argv), settings=_settings(url, **settings), ask=ask or _no_prompt)


def _no_prompt(prompt):
    raise AssertionError("no password prompt expected")


def _answers(*values):
    it = iter(values)
    return lambda prompt: next(it)


class _Db:
    """Read the database the CLI wrote, then let go of the file (Windows)."""

    def __init__(self, url):
        self.db = Database(url)

    def __enter__(self):
        self.conn = self.db.engine.connect()
        return self.conn

    def __exit__(self, *exc):
        self.conn.close()
        self.db.engine.dispose()


def _token_from(output: str) -> str:
    link = next(line for line in output.splitlines() if "#t=" in line)
    return link.split("#t=", 1)[1].strip()


def _all_values(conn) -> str:
    return "\n".join(
        str(value)
        for table in metadata.sorted_tables
        for row in conn.execute(select(table))
        for value in row
    )


# --- parse_demo_users -------------------------------------------------------------------


def test_parse_demo_users_follows_the_frontend_rules():
    raw = (
        f" reviewer1:{H1} ,bad name:{H2},:{H2},noseparator,reviewer2:notahash,"
        f"r.e-v_3:{H3},reviewer1:{H2}"
    )
    assert parse_demo_users(raw) == {"reviewer1": H2, "r.e-v_3": H3}  # last one wins
    assert parse_demo_users(None) == {} and parse_demo_users("") == {}


# --- import-demo-users ------------------------------------------------------------------


def test_import_is_idempotent_and_keeps_the_hashes(url, capsys):
    demo = SecretStr(f"reviewer1:{H1},reviewer2:{H2}")
    assert run(url, "import-demo-users", demo_users=demo) == 0
    assert capsys.readouterr().out.strip() == "imported: reviewer1, reviewer2; skipped: none"
    assert run(url, "import-demo-users", demo_users=demo) == 0
    assert capsys.readouterr().out.strip() == "imported: none; skipped: reviewer1, reviewer2"
    with _Db(url) as conn:
        r1 = get_user_by_username(conn, "reviewer1")
        assert (r1["password_hash"], r1["role"], r1["status"], r1["display_name"]) == (
            H1,
            "reviewer",
            "active",
            "reviewer1",
        )
        assert get_user_by_username(conn, "reviewer2")["password_hash"] == H2
        assert verify_password(r1["password_hash"], "one password") == (True, True)
        events, total = list_audit_events(conn, action="user.imported")
    assert total == 2
    assert {e["actor_username"] for e in events} == {"system:cli"}
    assert {e["target_label"] for e in events} == {"reviewer1", "reviewer2"}


def test_import_skips_existing_names_in_any_case(url, capsys):
    run(url, "import-demo-users", demo_users=SecretStr(f"Reviewer1:{H1}"))
    capsys.readouterr()
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H2},reviewer3:{H3}"))
    assert capsys.readouterr().out.strip() == "imported: reviewer3; skipped: reviewer1"
    with _Db(url) as conn:
        assert get_user_by_username(conn, "reviewer1")["password_hash"] == H1  # unchanged


def test_malformed_entries_are_never_printed(url, capsys):
    leaked = "MyRealPassword123"
    raw = f"reviewer1:{H1},reviewer2:{leaked},{leaked},bad name:{H2}"
    assert run(url, "import-demo-users", demo_users=SecretStr(raw)) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == "imported: reviewer1; skipped: none"
    for text in (leaked, "bad name", H1, H2):
        assert text not in captured.out + captured.err


def test_import_without_demo_users_is_not_configured(url, capsys):
    assert run(url, "import-demo-users") == 2
    assert "DEMO_USERS is not set" in capsys.readouterr().err


# --- create-admin -----------------------------------------------------------------------


def test_create_admin_prints_a_link_whose_token_is_stored_only_as_a_hash(url, capsys):
    code = run(
        url,
        "create-admin",
        "--username",
        "admin",
        "--display-name",
        "B. Admin",
        "--email",
        "admin@example.org",
        app_base_url="https://app.example.org/",
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "https://app.example.org/invite#t=" in out  # trailing slash of the base removed
    token = _token_from(out)
    assert len(token) >= 43
    with _Db(url) as conn:
        admin = get_user_by_username(conn, "admin")
        assert (admin["role"], admin["status"], admin["password_hash"]) == (
            "admin",
            "invited",
            None,
        )
        row = find_token_by_hash(conn, hashlib.sha256(token.encode()).hexdigest())
        assert (row["user_id"], row["purpose"], row["used_at"]) == (admin["id"], "invite", None)
        hours = (row["expires_at"] - row["created_at"]).total_seconds() / 3600
        assert round(hours) == 72
        assert token not in _all_values(conn)  # the token itself is nowhere in the database
        (event,) = list_audit_events(conn, action="user.invited")[0]
    assert event["actor_username"] == "system:cli" and event["target_label"] == "admin"
    assert event["details"] == {"role": "admin", "ttl_hours": 72}


def test_invite_lifetime_is_a_setting(url, capsys):
    run(url, "create-admin", "--username", "admin", "--display-name", "A", invite_ttl_hours=1)
    token = _token_from(capsys.readouterr().out)
    with _Db(url) as conn:
        row = find_token_by_hash(conn, hashlib.sha256(token.encode()).hexdigest())
    assert round((row["expires_at"] - row["created_at"]).total_seconds()) == 3600


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--username", "ADMIN", "--display-name", "X"], "username already exists"),
        (["--username", "other", "--display-name", "X", "--email", "A@X.org"], "email"),
        (["--username", "bad name", "--display-name", "X"], "username:"),
        (["--username", "other", "--display-name", "   "], "display name"),
    ],
)
def test_create_admin_refusals(url, capsys, argv, message):
    run(url, "create-admin", "--username", "admin", "--display-name", "A", "--email", "a@x.org")
    capsys.readouterr()
    assert run(url, "create-admin", *argv) == 1
    assert message in capsys.readouterr().err
    with _Db(url) as conn:
        assert get_user_by_username(conn, "other") is None


def test_create_admin_with_password_prompt_makes_an_active_admin(url, capsys):
    prompts = []

    def ask(prompt):
        prompts.append(prompt)
        return GOOD

    code = run(
        url, "create-admin", "--username", "admin", "--display-name", "B. Admin",
        "--password-prompt", ask=ask,
    )  # fmt: skip
    assert code == 0 and len(prompts) == 2
    out = capsys.readouterr().out
    assert out.strip() == "created active admin admin" and GOOD not in out
    with _Db(url) as conn:
        admin = get_user_by_username(conn, "admin")
        assert (admin["role"], admin["status"]) == ("admin", "active")
        assert admin["password_hash"].startswith("$argon2id$")
        assert admin["password_changed_at"] is not None
        assert verify_password(admin["password_hash"], GOOD) == (True, False)
        assert conn.execute(select(auth_tokens)).all() == []  # no link
        assert GOOD not in _all_values(conn)
        assert list_audit_events(conn, action="user.created")[1] == 1


@pytest.mark.parametrize(
    ("answers", "message"),
    [
        ((GOOD, GOOD + "x"), "do not match"),
        (("tiny pw", "tiny pw"), "password refused: too_short"),
        (("admin is my long passphrase",) * 2, "password refused: contains_username"),
    ],
)
def test_password_prompt_refusals_create_nothing(url, capsys, answers, message):
    code = run(
        url, "create-admin", "--username", "admin", "--display-name", "B. Admin",
        "--password-prompt", ask=_answers(*answers),
    )  # fmt: skip
    assert code == 1
    err = capsys.readouterr().err
    assert message in err and answers[0] not in err
    with _Db(url) as conn:
        assert get_user_by_username(conn, "admin") is None


def test_password_is_never_a_command_line_argument(url):
    with pytest.raises(SystemExit):
        run(url, "create-admin", "--username", "a", "--display-name", "A", "--password", GOOD)


# --- reset-link -------------------------------------------------------------------------


def test_reset_link_replaces_older_reset_tokens(url, capsys):
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H1}"))
    assert run(url, "reset-link", "--username", "REVIEWER1") == 0
    first = _token_from(capsys.readouterr().out)
    assert run(url, "reset-link", "--username", "reviewer1") == 0
    out = capsys.readouterr().out
    second = _token_from(out)
    assert "http://localhost:3000/reset-password#t=" in out
    with _Db(url) as conn:
        assert find_token_by_hash(conn, hashlib.sha256(first.encode()).hexdigest()) is None
        row = find_token_by_hash(conn, hashlib.sha256(second.encode()).hexdigest())
        assert row["purpose"] == "reset"
        assert round((row["expires_at"] - row["created_at"]).total_seconds()) == 30 * 60
        assert second not in _all_values(conn)
        events, total = list_audit_events(conn, action="auth.password_reset_requested")
    assert total == 2 and events[0]["details"] == {"ttl_minutes": 30}


def test_reset_link_keeps_invite_tokens(url, capsys):
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H1}"))
    with _Db(url) as conn, conn.begin():
        user = get_user_by_username(conn, "reviewer1")
        add_token(
            conn, user_id=user["id"], purpose="invite", token_hash="a" * 64, expires_at=utcnow()
        )
    run(url, "reset-link", "--username", "reviewer1")
    with _Db(url) as conn:
        assert find_token_by_hash(conn, "a" * 64) is not None


@pytest.mark.parametrize("status", ["invited", "disabled", "deleted", None])
def test_reset_link_only_for_active_users(url, capsys, status):
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H1}"))
    if status:
        with _Db(url) as conn, conn.begin():
            update_user(conn, get_user_by_username(conn, "reviewer1")["id"], status=status)
    name = "reviewer1" if status else "nobody"
    assert run(url, "reset-link", "--username", name) == 1
    captured = capsys.readouterr()
    assert "no active user" in captured.err and "#t=" not in captured.out


# --- unlock -----------------------------------------------------------------------------


def test_unlock_clears_the_lock(url, capsys):
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H1}"))
    with _Db(url) as conn, conn.begin():
        user = get_user_by_username(conn, "reviewer1")
        update_user(conn, user["id"], failed_attempts=10, locked_until=utcnow())
    capsys.readouterr()
    assert run(url, "unlock", "--username", "Reviewer1") == 0
    assert capsys.readouterr().out.strip() == "unlocked reviewer1"
    with _Db(url) as conn:
        user = get_user_by_username(conn, "reviewer1")
        assert (user["failed_attempts"], user["locked_until"]) == (0, None)
        (event,) = list_audit_events(conn, action="user.unlocked")[0]
    assert event["actor_username"] == "system:cli" and event["target_id"] == user["id"]


def test_unlock_unknown_user(url, capsys):
    assert run(url, "unlock", "--username", "nobody") == 1
    assert "no user" in capsys.readouterr().err


# --- configuration ----------------------------------------------------------------------


def test_without_database_url_it_says_so(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    s = Settings(_env_file=None)
    assert main(["unlock", "--username", "x"], settings=s) == 2
    assert "DATABASE_URL is not set" in capsys.readouterr().err


def test_every_command_writes_its_audit_row_and_nothing_secret(url, capsys):
    run(url, "import-demo-users", demo_users=SecretStr(f"reviewer1:{H1}"))
    run(url, "create-admin", "--username", "admin", "--display-name", "A")
    run(url, "reset-link", "--username", "reviewer1")
    run(url, "unlock", "--username", "reviewer1")
    with _Db(url) as conn:
        rows = [dict(r._mapping) for r in conn.execute(select(audit_events))]
    assert [r["action"] for r in rows] == [
        "user.imported",
        "user.invited",
        "auth.password_reset_requested",
        "user.unlocked",
    ]
    assert all(r["actor_username"] == "system:cli" and r["outcome"] == "success" for r in rows)
    assert H1 not in str(rows)


def test_app_base_url_must_be_http(monkeypatch):
    monkeypatch.setenv("APP_BASE_URL", "javascript:alert(1)")
    with pytest.raises(ValueError):
        Settings(_env_file=None)
    monkeypatch.setenv("APP_BASE_URL", " https://app.example.org/ ")
    assert Settings(_env_file=None).app_base_url == "https://app.example.org"


def test_module_entry_point_runs_main(monkeypatch):
    import runpy

    import priorauth.accounts.cli as cli

    monkeypatch.setattr(cli, "main", lambda: 0)
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("priorauth.accounts", run_name="__main__")
    assert exc.value.code == 0
