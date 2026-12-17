"""Password hashing, legacy bcrypt, the dummy hash and the password rules (guide ch. 7)."""

import logging

import pytest

pytest.importorskip("argon2")
pytest.importorskip("bcrypt")
pytest.importorskip("pydantic_settings")

import bcrypt
from argon2 import PasswordHasher

from priorauth.accounts import passwords
from priorauth.accounts.passwords import (
    check_password,
    common_passwords,
    hash_password,
    normalize,
    verify_password,
)
from priorauth.config import Settings

GOOD = "correct horse battery staple"  # 28 characters, four words
COMPOSED = "café au lait sur la terrasse"  # é as one code point
DECOMPOSED = "café au lait sur la terrasse"  # e + combining acute


def _settings(**kw) -> Settings:
    kw.setdefault("offline", True)
    return Settings(_env_file=None, **kw)


def _bcrypt(password: bytes, prefix: str = "$2b$") -> str:
    h = bcrypt.hashpw(password, bcrypt.gensalt(rounds=4)).decode()
    return prefix + h[4:]


# --- hashing and verification -----------------------------------------------------------


def test_hash_is_argon2id_and_verifies():
    h = hash_password(GOOD)
    assert h.startswith("$argon2id$") and GOOD not in h
    assert verify_password(h, GOOD) == (True, False)
    assert verify_password(h, GOOD + "!") == (False, False)


def test_hashes_are_salted():
    assert hash_password(GOOD) != hash_password(GOOD)


def test_nfkc_composed_and_decomposed_match():
    assert normalize(COMPOSED) == normalize(DECOMPOSED)
    assert verify_password(hash_password(COMPOSED), DECOMPOSED) == (True, False)
    assert verify_password(hash_password(DECOMPOSED), COMPOSED) == (True, False)


def test_outdated_argon2_parameters_ask_for_a_rehash():
    old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(GOOD)
    assert verify_password(old, GOOD) == (True, True)
    assert verify_password(old, "wrong") == (False, False)  # never rehash on a wrong password


def test_malformed_argon2_hash_is_a_failure_not_an_error():
    assert verify_password("$argon2id$v=19$garbage", GOOD) == (False, False)


@pytest.mark.parametrize("prefix", ["$2a$", "$2b$", "$2y$"])
def test_legacy_bcrypt_verifies_and_asks_for_a_rehash(prefix):
    h = _bcrypt(GOOD.encode(), prefix)
    assert verify_password(h, GOOD) == (True, True)
    assert verify_password(h, "wrong password here") == (False, False)


def test_legacy_bcrypt_is_checked_as_typed_without_nfkc():
    h = _bcrypt(DECOMPOSED.encode())  # bcryptjs hashed the raw text
    assert verify_password(h, DECOMPOSED) == (True, True)


def test_legacy_bcrypt_ignores_bytes_after_72_like_bcryptjs():
    long = "x" * 100
    h = _bcrypt(long.encode()[:72])
    assert verify_password(h, long) == (True, True)  # no ValueError from bcrypt 5
    assert verify_password(h, "x" * 72 + "anything") == (True, True)


@pytest.mark.parametrize("bad", ["$2b$12$tooshort", "$2b$12$" + "é" * 53])
def test_malformed_bcrypt_hash_is_a_failure_not_an_error(bad):
    assert verify_password(bad, GOOD) == (False, False)


@pytest.mark.parametrize("stored", [None, "", "plaintext", "sha256$abc", "$1$md5crypt"])
def test_no_usable_hash_checks_the_dummy_and_fails(stored, monkeypatch):
    calls = []
    real = passwords._verify_dummy
    monkeypatch.setattr(passwords, "_verify_dummy", lambda pw: calls.append(1) or real(pw))
    assert verify_password(stored, GOOD) == (False, False)
    assert calls == [1]  # same work as a real check, so timing gives nothing away


def test_even_the_dummy_password_never_signs_anyone_in(monkeypatch):
    known = PasswordHasher().hash(GOOD)
    monkeypatch.setattr(passwords, "_dummy_hash", lambda: known)
    assert verify_password(None, GOOD) == (False, False)


def test_dummy_hash_is_made_once():
    assert passwords._dummy_hash() is passwords._dummy_hash()
    assert passwords._dummy_hash().startswith("$argon2id$")


def test_nothing_is_logged(caplog):
    caplog.set_level(logging.DEBUG)
    h = hash_password(GOOD)
    verify_password(h, GOOD)
    verify_password(_bcrypt(GOOD.encode()), GOOD)
    verify_password(None, GOOD)
    check_password(GOOD, "reviewer1", "A. Reviewer", settings=_settings())
    text = caplog.text
    assert GOOD not in text and h not in text


# --- rules ------------------------------------------------------------------------------


def test_a_long_passphrase_passes():
    assert check_password(GOOD, "reviewer1", "Dr. A. Reviewer", settings=_settings()) is None


def test_reads_settings_itself_and_stays_offline(monkeypatch):
    import httpx

    monkeypatch.setattr(httpx, "Client", lambda *a, **k: pytest.fail("network call"))
    assert check_password(GOOD, "reviewer1", "A. Reviewer") is None  # conftest: OFFLINE=1


@pytest.mark.parametrize(
    ("password", "reason"),
    [
        ("x" * 14, "too_short"),  # acceptance criterion: a 14-character password is refused
        ("passwordpassword123", "common"),  # acceptance criterion (contains nothing else)
        ("y" * 129, "too_long"),
        ("my reviewer1 passphrase", "contains_username"),
        ("my REVIEWER1 passphrase", "contains_username"),
        ("carla always walks home", "contains_name"),
        ("NEWCOMER days are long", "contains_name"),  # name parts match inside words too
        ("priorauth is my password", "common"),
        ("PriorAuth Intelligence!", "common"),
        ("password123456789!", "common"),  # a listed password plus digits and symbols
        ("qwertyqwertyqwerty", "common"),  # a listed password repeated
        ("dragondragondragon2026", "common"),  # repeated, then digits
        ("battery horse 1234567", None),  # digits at the end of a non-listed phrase are fine
    ],
)
def test_rules_and_reasons(password, reason):
    got = check_password(password, "reviewer1", "Carla New", settings=_settings())
    assert got == reason


def test_common_list_entry_long_enough_to_reach_the_check(monkeypatch):
    monkeypatch.setattr(passwords, "common_passwords", lambda: frozenset({"a" * 15}))
    assert check_password("A" * 15, "reviewer1", "Carla", settings=_settings()) == "common"


def test_exactly_the_minimum_length_passes_and_the_minimum_is_a_setting():
    fifteen = "abcdefghijklmno"
    assert check_password(fifteen, "reviewer1", "Carla", settings=_settings()) is None
    assert check_password(fifteen[:12], "reviewer1", "Carla", settings=_settings()) == "too_short"
    twelve = _settings(password_min_length=12)
    assert check_password(fifteen[:12], "reviewer1", "Carla", settings=twelve) is None
    at_max = ("correct horse battery staple " * 5)[:128]
    assert check_password(at_max, "reviewer1", "Carla", settings=_settings()) is None
    assert check_password("y" * 128, "reviewer1", "Carla", settings=_settings()) == "common"


def test_length_counts_characters_after_nfkc():
    # 15 characters, but more than 15 bytes and more code points before NFKC
    pw = "é" * 15
    assert len(pw) == 30 and len(normalize(pw)) == 15
    assert check_password(pw, "reviewer1", "Carla", settings=_settings()) is None
    assert check_password("é" * 14, "reviewer1", "Carla", settings=_settings()) == "too_short"


def test_short_usernames_and_name_parts_are_not_checked():
    # "jd" and "A." would refuse far too many passwords; "Dr" too.
    assert check_password(GOOD + " jd", "jd", "Dr. A. Jo", settings=_settings()) is None


def test_display_name_is_normalized():
    reason = check_password(
        "un café pour tous les gens", "reviewer1", "Café Lait", settings=_settings()
    )
    assert reason == "contains_name"


def test_breached_password_is_refused(monkeypatch):
    seen = []

    def fake(pw, settings):
        seen.append(pw)
        return "breached"

    monkeypatch.setattr(passwords, "check_pwned", fake)
    s = _settings(offline=False)
    assert check_password(DECOMPOSED, "reviewer1", "Carla", settings=s) == "breached"
    assert seen == [normalize(DECOMPOSED)]  # the normalized password is the one checked


@pytest.mark.parametrize("result", ["clean", "unknown", "off"])
def test_other_pwned_results_accept_the_password(monkeypatch, result):
    monkeypatch.setattr(passwords, "check_pwned", lambda pw, settings: result)
    assert check_password(GOOD, "reviewer1", "Carla", settings=_settings()) is None


def test_cheap_rules_run_before_the_breach_check(monkeypatch):
    monkeypatch.setattr(passwords, "check_pwned", lambda pw, settings: pytest.fail("called"))
    assert check_password("short", "reviewer1", "Carla", settings=_settings()) == "too_short"
    assert check_password("password", "reviewer1", "Carla", settings=_settings()) == "too_short"


def test_common_list_is_bundled_lower_cased_and_has_no_comments():
    common = common_passwords()
    assert len(common) >= 10_000
    assert {"password", "123456", "qwerty"} <= common
    assert not any(p.startswith("#") for p in common)
    assert all(p == p.casefold() for p in common)
    assert common_passwords() is common  # read once


# --- settings ---------------------------------------------------------------------------


def test_settings_defaults_and_env_names(monkeypatch):
    s = Settings(_env_file=None)
    assert (s.password_min_length, s.pwned_passwords) == (15, "on")
    monkeypatch.setenv("PASSWORD_MIN_LENGTH", "12")
    monkeypatch.setenv("PWNED_PASSWORDS", "off")
    s = Settings(_env_file=None)
    assert (s.password_min_length, s.pwned_passwords) == (12, "off")


@pytest.mark.parametrize(
    ("name", "value"), [("PASSWORD_MIN_LENGTH", "7"), ("PWNED_PASSWORDS", "x")]
)
def test_settings_refuse_bad_values(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError):
        Settings(_env_file=None)
