"""Password hashing, verification and the password rules (Reviewer Accounts Guide ch. 7).

Hashing: Argon2id through argon2-cffi with its default parameters (they meet the OWASP
minimum). Passwords are Unicode-normalized (NFKC) first, so the same password typed on two
keyboards matches. Hashing is slow on purpose: callers in async code run it in a worker
thread (asyncio.to_thread).

Legacy bcrypt: accounts imported from DEMO_USERS keep their bcrypt hash ($2a/$2b/$2y). It
still verifies, and verify_password then says needs_rehash so the caller stores an Argon2id
hash instead ("rehash on login"). bcryptjs made those hashes from the password exactly as
typed and ignored everything after 72 bytes, so they are checked the same way.

Timing: with no usable hash (unknown user, invited, deleted) the password is still checked
against a dummy Argon2id hash, so a wrong username and a wrong password take about the same
time and the answer gives nothing away.

Rules (check_password returns the first that fails, as a reason code the API passes on):
too_short, too_long, contains_username, contains_name, common, breached. No composition
rules and no forced expiry: NIST SP 800-63B-4 advises against both. The form shows the same
checks as hints; this module decides.

Settings are read fresh per call unless given, so a cached copy can never bypass
PRIORAUTH_OFFLINE (the breached check makes an HTTP call).
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from contextlib import suppress
from functools import lru_cache
from importlib.resources import files
from typing import Literal

import bcrypt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from priorauth.accounts.pwned import check_pwned
from priorauth.config import Settings

MAX_LENGTH = 128  # NIST: allow at least 64; a cap stops a 1 MB "password" slowing hashing
BCRYPT_PREFIXES = ("$2a$", "$2b$", "$2y$")
BCRYPT_MAX_BYTES = 72  # bcrypt (and bcryptjs) ignore the rest
ARGON2_PREFIX = "$argon2"
MIN_NAME_PART = 3  # shorter username or name parts ("A.", "Dr") would refuse too much
APP_WORDS = ("priorauth",)
TRAILING_PADDING = "0123456789!@#$%^&*()-_=+.,?~ "  # what people add to a common password

Reason = Literal[
    "too_short", "too_long", "contains_username", "contains_name", "common", "breached"
]

_hasher = PasswordHasher()


def normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    """An Argon2id hash of the normalized password. Never log the result."""
    return _hasher.hash(normalize(password))


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    # A hash of a random string nobody knows, made once per process.
    return _hasher.hash(secrets.token_urlsafe(32))


def _verify_dummy(password: str) -> None:
    with suppress(VerificationError):  # it never matches; only the work matters
        _hasher.verify(_dummy_hash(), normalize(password))


def _verify_bcrypt(stored: str, password: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:BCRYPT_MAX_BYTES], stored.encode("ascii"))
    except ValueError:  # malformed hash (UnicodeEncodeError is a ValueError too)
        return False


def verify_password(stored: str | None, password: str) -> tuple[bool, bool]:
    """(ok, needs_rehash). needs_rehash is True only after a correct password whose hash is
    legacy bcrypt or Argon2 with outdated parameters: then store hash_password(password).
    No hash, or one in an unknown format: checked against a dummy hash, returns (False, False)."""
    if stored and stored.startswith(BCRYPT_PREFIXES):
        ok = _verify_bcrypt(stored, password)
        return ok, ok
    if stored and stored.startswith(ARGON2_PREFIX):
        try:
            _hasher.verify(stored, normalize(password))
        except (VerificationError, InvalidHashError):
            return False, False
        return True, _hasher.check_needs_rehash(stored)
    _verify_dummy(password)
    return False, False


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    """The bundled list (10 000 entries), lower-cased; lines starting with # are comments."""
    text = files("priorauth.accounts").joinpath("common_passwords.txt").read_text("utf-8")
    return frozenset(
        line.strip().casefold()
        for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    )


def _is_common(folded: str) -> bool:
    """In the list as is, with digits or symbols added at the end ("password123!"), or a
    listed password repeated ("passwordpassword"): length alone does not make those safe,
    and the breached check may be off or unreachable."""
    common = common_passwords()
    if folded in common or any(word in folded for word in APP_WORDS):
        return True
    base = folded.rstrip(TRAILING_PADDING)
    if base in common:
        return True
    for size in range(1, len(base) // 2 + 1):
        if (
            len(base) % size == 0
            and base[:size] in common
            and base[:size] * (len(base) // size) == base
        ):
            return True
    return False


def _name_parts(display_name: str) -> list[str]:
    parts = re.findall(r"\w+", normalize(display_name).casefold())
    return [p for p in parts if len(p) >= MIN_NAME_PART]


def check_password(
    password: str,
    username: str,
    display_name: str,
    *,
    settings: Settings | None = None,
) -> Reason | None:
    """None when the password may be used, else the first rule it breaks."""
    s = settings or Settings()
    pw = normalize(password)
    if len(pw) < s.password_min_length:
        return "too_short"
    if len(pw) > MAX_LENGTH:
        return "too_long"
    folded = pw.casefold()
    user = normalize(username).casefold()
    if len(user) >= MIN_NAME_PART and user in folded:
        return "contains_username"
    if any(part in folded for part in _name_parts(display_name)):
        return "contains_name"
    if _is_common(folded):
        return "common"
    if check_pwned(pw, settings=s) == "breached":
        return "breached"
    return None
