"""One-time tokens for invite and password-reset links.

Why only the hash is stored: the token is the secret in the link. storage/accounts.py keeps
its SHA-256, so a copy of the database (or a log of it) cannot be turned into a working link.
SHA-256 without a salt is enough here because the token is 32 random bytes, not a
guessable password.
"""

from __future__ import annotations

import hashlib
import secrets

TOKEN_BYTES = 32  # 256 bits; token_urlsafe gives 43 characters


def hash_token(token: str) -> str:
    """SHA-256 of the token as 64 lower-case hex characters (what auth_tokens stores)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> tuple[str, str]:
    """A fresh URL-safe token and its hash. Put the token in the link, store the hash."""
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, hash_token(token)
