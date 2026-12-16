"""GET /health: status, version and booleans only (never a secret)."""

from pydantic import SecretStr

from priorauth.api.routes import health as health_route

from .support import make_api


def test_health_ok_with_a_database(api):
    r = api.get("/health", key=None)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["version"]
    assert set(body["checks"]) == {"database", "tesseract", "gemini_key"}
    assert body["checks"]["database"] is True
    assert all(isinstance(v, bool) for v in body["checks"].values())


def test_health_never_shows_a_key(tmp_path):
    api = make_api(tmp_path, gemini_api_key=SecretStr("AIza-secret-value"))
    r = api.get("/health", key=None)
    assert r.json()["checks"]["gemini_key"] is True
    assert "AIza" not in r.text


def test_health_is_degraded_when_the_database_fails(api, monkeypatch):
    def broken():
        raise RuntimeError("connection refused")

    monkeypatch.setattr(api.runtime.db.engine, "connect", broken)
    r = api.get("/health", key=None)
    assert r.status_code == 200
    assert r.json()["status"] == "degraded" and r.json()["checks"]["database"] is False
    assert "refused" not in r.text


def test_health_does_not_build_the_graph(tmp_path, monkeypatch):
    api = make_api(tmp_path)
    api.app.state.runtime = None  # as in production before the first case request
    monkeypatch.setattr(health_route, "open_database", lambda settings: None)
    r = api.get("/health", key=None)
    assert r.json()["checks"]["database"] is False
    assert api.app.state.runtime is None
