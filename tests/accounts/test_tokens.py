"""Invite and reset tokens: random, URL-safe, stored only as SHA-256."""

import hashlib
import re

from priorauth.accounts.tokens import hash_token, new_token


def test_new_token_is_long_url_safe_and_random():
    tokens = {new_token()[0] for _ in range(50)}
    assert len(tokens) == 50
    for token in tokens:
        assert len(token) >= 43 and re.fullmatch(r"[A-Za-z0-9_-]+", token)


def test_hash_is_64_lower_case_hex_and_matches_the_token():
    token, digest = new_token()
    assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert digest == hash_token(token) == hashlib.sha256(token.encode()).hexdigest()
    assert token not in digest


def test_hash_fits_the_auth_tokens_table():
    import pytest

    pytest.importorskip("sqlalchemy")
    from priorauth.storage.accounts import TOKEN_HASH_RE

    assert TOKEN_HASH_RE.fullmatch(new_token()[1])
