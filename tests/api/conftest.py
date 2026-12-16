"""Fixtures for the HTTP API tests; the app they build is described in support.py."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("slowapi")
pytest.importorskip("langgraph")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from priorauth.api.limits import limiter

from .support import Api, make_api


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """The limiter is module-level (slowapi decorators bind it): no test sees another's
    counts."""
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def api(tmp_path) -> Api:
    return make_api(tmp_path)
