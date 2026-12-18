"""POST /cases over HTTP: status codes, the error body shape, and sample cases without gold
files. Storage is a tmp LocalStorage, the database in-memory SQLite, uploads a mocked
Vercel Blob (httpx.MockTransport): no network."""

from pathlib import Path

import pytest

pytest.importorskip("fastapi")
httpx = pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from fastapi.testclient import TestClient

from priorauth.api.main import create_app
from priorauth.api.routes import cases as routes
from priorauth.config import Settings
from priorauth.service.uploads import MAX_BYTES, BlobUrlFetcher
from priorauth.storage import LocalStorage
from priorauth.storage.db import Database

from .support import seed_users

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "data" / "cases" / "case_001" / "documents"
BLOB = "https://store123.private.blob.vercel-storage.com/uploads/"
PDF = (DOCS / "referral_order.pdf").read_bytes()
PNG = (DOCS / "insurance_card.png").read_bytes()
GOLD_NAMES = {"gold.json", "sources.json", "clean"}
KEY = "test-api-key"  # every route but /health needs X-API-Key (tests/api/test_auth.py)

FILES = {
    "referral_order.pdf": PDF,
    "insurance_card.png": PNG,
    "big.pdf": b"%PDF-" + b"0" * MAX_BYTES,
    "insurance_card.heic": b"\x00\x00\x00\x18ftypheic",
}


def blob_handler(request: httpx.Request) -> httpx.Response:
    data = FILES.get(request.url.path.rsplit("/", 1)[-1])
    return httpx.Response(404) if data is None else httpx.Response(200, content=data)


@pytest.fixture
def env(tmp_path):
    storage = LocalStorage(tmp_path / "runs", tmp_path / "cases")
    db = Database("sqlite://")
    db.create_all()
    app = create_app(Settings(_env_file=None, backend_api_key=KEY))
    app.state.accounts_db = db  # current_user looks the caller up here (no runtime)
    (reviewer,) = [u for u in seed_users(db).values() if u["role"] == "reviewer"]
    app.dependency_overrides[routes.storage_dep] = lambda: storage
    app.dependency_overrides[routes.database_dep] = lambda: db
    app.dependency_overrides[routes.fetcher_dep] = lambda: BlobUrlFetcher(
        "t", client=httpx.Client(transport=httpx.MockTransport(blob_handler))
    )
    identity = {
        "X-API-Key": KEY,
        "X-Reviewer": reviewer["username"],
        "X-User-Id": reviewer["id"],
        "X-Session-Version": str(reviewer["session_version"]),
    }
    client = TestClient(app, raise_server_exceptions=False, headers=identity)
    return client, storage, db, tmp_path


def files(*names: str) -> list[dict]:
    return [{"url": BLOB + n, "name": n} for n in names]


def assert_error(r, status: int, code: str) -> dict:
    assert r.status_code == status, r.text
    body = r.json()
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code and body["error"]["message"]
    assert "Traceback" not in r.text
    return body["error"]


def test_happy_path_201(env):
    client, storage, db, _ = env
    r = client.post(
        "/cases",
        json={"files": files("referral_order.pdf", "insurance_card.png"), "as_of": "2026-12-01"},
    )
    assert r.status_code == 201, r.text
    case_id = r.json()["case_id"]
    assert set(r.json()) == {"case_id"}
    assert len(storage.list_documents(case_id)) == 2
    assert db.get_case(case_id)["status"] == "new"
    assert sorted(d["original_name"] for d in db.list_documents(case_id)) == [
        "insurance_card.png",
        "referral_order.pdf",
    ]


def test_too_large_413(env):
    client, *_ = env
    assert_error(client.post("/cases", json={"files": files("big.pdf")}), 413, "file_too_large")


def test_unsupported_type_415(env):
    client, *_ = env
    err = assert_error(
        client.post("/cases", json={"files": files("insurance_card.heic")}),
        415,
        "unsupported_type",
    )
    assert "insurance_card.heic" in err["message"] and "PDF, DOCX, PNG or JPG" in err["message"]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"files": []}, "too_few_files"),
        ({"files": files(*["referral_order.pdf"] * 11)}, "too_many_files"),
        ({"files": [{"url": "https://evil.example.com/a.pdf", "name": "a.pdf"}]}, "invalid_url"),
        ({"files": files("missing.pdf")}, "upload_not_found"),
        ({"sample_case": "case_404"}, "unknown_sample_case"),
        ({"sample_case": "../case_001"}, "unknown_sample_case"),
        ({}, "invalid_request"),  # neither files nor sample_case
        ({"files": files("referral_order.pdf"), "sample_case": "case_001"}, "invalid_request"),
        ({"files": [{"url": BLOB + "a.pdf"}]}, "invalid_request"),  # name missing
        ({"files": files("referral_order.pdf"), "as_of": "not-a-date"}, "invalid_request"),
        ({"files": files("referral_order.pdf"), "extra": 1}, "invalid_request"),
        ({"files": "nope"}, "invalid_request"),
    ],
)
def test_422s(env, body, code):
    client, storage, db, tmp_path = env
    assert_error(client.post("/cases", json=body), 422, code)
    assert db.list_cases() == []
    assert not (tmp_path / "cases").exists() or not any((tmp_path / "cases").rglob("*.*"))


def test_malformed_json_is_422(env):
    client, *_ = env
    r = client.post("/cases", content=b"{not json", headers={"content-type": "application/json"})
    assert_error(r, 422, "invalid_request")


def test_validation_error_does_not_echo_the_value(env):
    client, *_ = env
    r = client.post("/cases", json={"files": files("referral_order.pdf"), "as_of": "SECRET-123"})
    assert "SECRET-123" not in r.text


def test_sample_case_201_without_gold_files(env, monkeypatch):
    client, storage, db, tmp_path = env
    monkeypatch.chdir(ROOT)  # the route reads samples from data/cases
    r = client.post("/cases", json={"sample_case": "case_002"})
    assert r.status_code == 201, r.text
    case_id = r.json()["case_id"]
    originals = sorted(p.name for p in (ROOT / "data/cases/case_002/documents").iterdir())
    assert sorted(d["original_name"] for d in db.list_documents(case_id)) == originals
    stored = list(tmp_path.rglob("*"))
    assert len([p for p in stored if p.is_file()]) == len(originals)
    assert not any(p.name in GOLD_NAMES for p in stored)


def test_no_database_is_503(env, monkeypatch):
    client, *_ = env
    client.app.dependency_overrides.pop(routes.database_dep)
    monkeypatch.setattr(routes, "open_database", lambda: None)
    assert_error(
        client.post("/cases", json={"sample_case": "case_001"}), 503, "database_not_configured"
    )


def test_unexpected_error_is_500_without_details(env):
    client, *_ = env

    class Exploding:
        def fetch(self, url, max_bytes):
            raise RuntimeError("secret internal detail")

    client.app.dependency_overrides[routes.fetcher_dep] = lambda: Exploding()
    r = client.post("/cases", json={"files": files("referral_order.pdf")})
    assert_error(r, 500, "internal_error")
    assert "secret" not in r.text


def test_openapi_lists_post_cases(env):
    client, *_ = env
    assert "post" in client.get("/openapi.json").json()["paths"]["/cases"]
