"""OpenAPI export for the frontend's generated types (npm run gen:api)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("slowapi")
pytest.importorskip("langgraph")
pytest.importorskip("sqlalchemy")

from priorauth.api.openapi_export import main, openapi_document, render

ROOT = Path(__file__).resolve().parents[2]
COMMITTED = ROOT / "frontend" / "openapi.json"


def test_document_lists_the_api_routes() -> None:
    doc = openapi_document()
    assert doc["info"]["title"] == "PriorAuth Intelligence API"
    assert "/health" in doc["paths"]
    assert "/cases" in doc["paths"]


def test_render_is_deterministic_json() -> None:
    first = render(openapi_document())
    assert first == render(openapi_document())
    assert first.endswith("\n")
    assert json.loads(first)["openapi"].startswith("3.")


def test_main_writes_lf_utf8_file(tmp_path: Path) -> None:
    out = tmp_path / "openapi.json"
    assert main(["--out", str(out)]) == 0
    raw = out.read_bytes()
    assert b"\r\n" not in raw
    assert raw.decode("utf-8") == render(openapi_document())


def test_committed_frontend_openapi_is_current() -> None:
    """frontend/openapi.json must match the API; if this fails, run npm run gen:openapi
    and npm run gen:api in frontend/ and commit both files."""
    assert COMMITTED.read_text(encoding="utf-8") == render(openapi_document())
