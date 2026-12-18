"""Has this password appeared in a known data breach? (Have I Been Pwned, range API.)

Why the password never leaves the server: k-anonymity. We send only the first 5 hex
characters of the password's SHA-1, get back every hash suffix that starts with them, and
compare locally. Add-Padding: true makes the service add fake entries (count 0), so the size
of the answer does not hint at the prefix either.

Why a failure accepts the password: the service is a second line of defence (the length
rule and the local common-password list always apply). If it does not answer within 2 s,
check_pwned returns "unknown" and the caller accepts; the warning names only the exception
type, never the password or its hash.

Off (no HTTP call at all) when PRIORAUTH_OFFLINE is set (tests) or PWNED_PASSWORDS=off.
Settings are read fresh per call unless given, so a cached copy can never bypass offline.
"""

from __future__ import annotations

import hashlib
import logging
from typing import TYPE_CHECKING, Literal

from priorauth.config import Settings

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger(__name__)

RANGE_URL = "https://api.pwnedpasswords.com/range/"
TIMEOUT_SECONDS = 2.0
USER_AGENT = "priorauth-password-check"  # the service asks for one; generic on purpose

PwnedResult = Literal["breached", "clean", "unknown", "off"]


def _sha1_upper(password: str) -> str:
    # SHA-1 because the service indexes by it; this is a lookup key, not password storage.
    return hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()


def _found(body: str, suffix: str) -> bool:
    for line in body.splitlines():
        candidate, _, count = line.strip().partition(":")
        if candidate.upper() == suffix:
            return count.strip().isdigit() and int(count) > 0  # padding entries have count 0
    return False


def check_pwned(
    password: str,
    *,
    settings: Settings | None = None,
    client: httpx.Client | None = None,
) -> PwnedResult:
    """Ask the service about one password. Returns "breached" when it knows the password,
    "clean" when not, "unknown" when it could not be asked (timeout, error), "off" when the
    check is disabled."""
    s = settings or Settings()
    if s.offline or s.pwned_passwords == "off":
        return "off"
    digest = _sha1_upper(password)
    prefix, suffix = digest[:5], digest[5:]
    try:
        import httpx

        own_client = client is None
        http = client or httpx.Client(timeout=TIMEOUT_SECONDS)
        try:
            response = http.get(
                RANGE_URL + prefix,
                headers={"Add-Padding": "true", "User-Agent": USER_AGENT},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            body = response.text
        finally:
            if own_client:
                http.close()
    except Exception as exc:  # any failure: accept the password, say why by type only
        logger.warning("pwned-passwords check unavailable: %s", type(exc).__name__)
        return "unknown"
    return "breached" if _found(body, suffix) else "clean"
