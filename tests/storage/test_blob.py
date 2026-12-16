"""BlobStorage against a mocked HTTP client: no network, no real token.

FakeBlobApi plays the Vercel Blob API as the official SDK uses it (see storage/blob.py)
and records every request, so the tests check both behaviour and the exact HTTP calls.
"""

import json
from urllib.parse import unquote

import pytest

httpx = pytest.importorskip("httpx")

from priorauth.storage import Storage, StorageError
from priorauth.storage.blob import API_VERSION, DEFAULT_API_URL, BlobStorage

TOKEN = "vercel_blob_rw_store123_s3cr3tvalue"
DELIVERY = "https://store123.private.blob.vercel-storage.com/"


class FakeBlobApi:
    def __init__(self, page_size: int = 1000):
        self.blobs: dict[str, bytes] = {}  # pathname -> bytes
        self.requests: list[httpx.Request] = []
        self.page_size = page_size
        self.fail_with: tuple[int, dict | str] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("authorization") != f"Bearer {TOKEN}":
            return httpx.Response(403, json={"error": {"code": "forbidden", "message": "no"}})
        if self.fail_with:
            status, body = self.fail_with
            if isinstance(body, dict):
                return httpx.Response(status, json=body)
            return httpx.Response(status, text=body)
        url = str(request.url)
        if url.startswith(DELIVERY):
            data = self.blobs.get(unquote(request.url.path.lstrip("/")))
            return httpx.Response(404) if data is None else httpx.Response(200, content=data)
        params = request.url.params
        if request.method == "PUT":
            pathname = params["pathname"]
            self.blobs[pathname] = request.content
            return httpx.Response(200, json={"url": DELIVERY + pathname, "pathname": pathname})
        if request.method == "POST" and request.url.path == "/api/blob/delete":
            for u in json.loads(request.content)["urls"]:
                self.blobs.pop(u.removeprefix(DELIVERY), None)
            return httpx.Response(200, json={})
        if request.method == "GET" and "url" in params:
            pathname = params["url"]
            if pathname not in self.blobs:
                return httpx.Response(
                    404, json={"error": {"code": "not_found", "message": "not found"}}
                )
            return httpx.Response(200, json={"url": DELIVERY + pathname, "pathname": pathname})
        if request.method == "GET":
            names = sorted(p for p in self.blobs if p.startswith(params.get("prefix", "")))
            start = int(params.get("cursor", "0"))
            page = names[start : start + self.page_size]
            more = start + self.page_size < len(names)
            body = {
                "blobs": [
                    {"url": DELIVERY + p, "pathname": p, "size": len(self.blobs[p])} for p in page
                ],
                "hasMore": more,
                **({"cursor": str(start + self.page_size)} if more else {}),
            }
            return httpx.Response(200, json=body)
        return httpx.Response(400, json={"error": {"code": "bad_request", "message": "?"}})


@pytest.fixture
def api():
    return FakeBlobApi()


@pytest.fixture
def store(api):
    return BlobStorage(TOKEN, client=httpx.Client(transport=httpx.MockTransport(api)))


def test_is_a_storage(store):
    assert isinstance(store, Storage)


def test_put_sends_what_the_sdk_sends(store, api):
    url = store.save_document("case_001", "referral.pdf", b"%PDF", "application/pdf")
    req = api.requests[-1]
    assert req.method == "PUT"
    assert str(req.url) == f"{DEFAULT_API_URL}/?pathname=cases/case_001/documents/referral.pdf"
    assert req.headers["authorization"] == f"Bearer {TOKEN}"
    assert req.headers["x-api-version"] == API_VERSION
    assert req.headers["x-vercel-blob-store-id"] == "store123"
    assert req.headers["x-vercel-blob-access"] == "private"
    assert req.headers["x-add-random-suffix"] == "0"
    assert req.headers["x-allow-overwrite"] == "1"
    assert req.headers["x-content-type"] == "application/pdf"
    assert req.content == b"%PDF"
    assert url == DELIVERY + "cases/case_001/documents/referral.pdf"


def test_documents_round_trip_and_download(store, api, tmp_path):
    store.save_document("case_001", "referral.pdf", b"%PDF")
    store.save_document("case_001", "clinical_note.docx", b"docx")
    store.save_document("case_010", "referral.pdf", b"other case")
    assert store.list_documents("case_001") == ["clinical_note.docx", "referral.pdf"]
    list_req = api.requests[-1]
    assert list_req.method == "GET" and list_req.url.params["prefix"] == "cases/case_001/documents/"

    case_dir = store.download_case_to("case_001", tmp_path)
    assert case_dir == tmp_path / "case_001"
    assert (case_dir / "documents" / "referral.pdf").read_bytes() == b"%PDF"
    assert sorted(p.name for p in (case_dir / "documents").iterdir()) == [
        "clinical_note.docx",
        "referral.pdf",
    ]
    download = api.requests[-1]
    assert str(download.url).startswith(DELIVERY)
    assert download.headers["authorization"] == f"Bearer {TOKEN}"  # private store


def test_get_document(store, api):
    store.save_document("case_001", "referral.pdf", b"%PDF")
    assert store.get_document("case_001", "referral.pdf") == b"%PDF"
    head = api.requests[-2]
    assert (
        head.method == "GET" and head.url.params["url"] == "cases/case_001/documents/referral.pdf"
    )
    assert store.get_document("case_001", "missing.pdf") is None


def test_list_follows_the_cursor(api, store):
    api.page_size = 2
    for i in range(5):
        store.save_document("case_001", f"doc{i}.pdf", b"x")
    assert store.list_documents("case_001") == [f"doc{i}.pdf" for i in range(5)]
    cursors = [r.url.params.get("cursor") for r in api.requests if r.method == "GET"]
    assert cursors == [None, "2", "4"]


def test_packet_files_round_trip(store, api):
    files = {"letter.txt": b"CPT 72148", "packet.json": b"{}"}
    assert store.save_packet_files("case_001", files) == "runs/case_001/"
    puts = {r.url.params["pathname"]: r for r in api.requests if r.method == "PUT"}
    assert set(puts) == {"runs/case_001/letter.txt", "runs/case_001/packet.json"}
    assert puts["runs/case_001/packet.json"].headers["x-content-type"] == "application/json"
    assert store.get_packet_file("case_001", "letter.txt") == b"CPT 72148"
    head = api.requests[-2]
    assert head.method == "GET" and head.url.params["url"] == "runs/case_001/letter.txt"


def test_missing_packet_file_is_none(store):
    assert store.get_packet_file("case_001", "approval.json") is None


def test_delete_case_removes_documents_and_packet_only(store, api):
    store.save_document("case_001", "referral.pdf", b"x")
    store.save_packet_files("case_001", {"letter.txt": b"x"})
    store.save_document("case_010", "referral.pdf", b"y")
    store.delete_case("case_001")
    delete = api.requests[-1]
    assert delete.method == "POST" and str(delete.url) == f"{DEFAULT_API_URL}/delete"
    assert sorted(json.loads(delete.content)["urls"]) == [
        DELIVERY + "cases/case_001/documents/referral.pdf",
        DELIVERY + "runs/case_001/letter.txt",
    ]
    assert set(api.blobs) == {"cases/case_010/documents/referral.pdf"}


def test_delete_of_an_empty_case_sends_no_delete(store, api):
    store.delete_case("case_001")
    assert all(r.method == "GET" for r in api.requests)


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (403, {"error": {"code": "forbidden", "message": "x"}}, "forbidden"),
        (429, {"error": {"code": "rate_limited", "message": "x"}}, "rate_limited"),
        (502, "<html>bad gateway</html>", "http_502"),
    ],
)
def test_errors_raise_storage_error_without_the_token(store, api, status, body, code):
    api.fail_with = (status, body)
    with pytest.raises(StorageError) as e:
        store.save_packet_files("case_001", {"letter.txt": b"x"})
    assert e.value.code == code
    assert "s3cr3t" not in str(e.value) and "s3cr3t" not in repr(e.value)


def test_network_errors_raise_storage_error_without_details():
    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.headers['authorization']}")

    store = BlobStorage(TOKEN, client=httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(StorageError) as e:
        store.list_documents("case_001")
    assert e.value.code == "network_error"
    assert "s3cr3t" not in str(e.value)
    assert e.value.__cause__ is None and e.value.__suppress_context__


def test_empty_token_is_refused():
    with pytest.raises(StorageError):
        BlobStorage("")


@pytest.mark.parametrize("bad", ["../x", "a/b", "", "x..y"])
def test_unsafe_ids_and_names_are_rejected_before_any_request(store, api, bad):
    with pytest.raises(ValueError):
        store.save_document(bad, "ok.pdf", b"x")
    with pytest.raises(ValueError):
        store.save_packet_files("case_001", {"letter.txt": b"x", bad: b"x"})
    with pytest.raises(ValueError):
        store.get_packet_file("case_001", bad)
    with pytest.raises(ValueError):
        store.get_document("case_001", bad)
    assert api.requests == []


def test_a_listed_name_with_a_path_is_never_written(store, api, tmp_path):
    api.blobs["cases/case_001/documents/sub/evil.pdf"] = b"x"
    api.blobs["cases/case_001/documents/ok.pdf"] = b"y"
    case_dir = store.download_case_to("case_001", tmp_path)
    assert [p.name for p in (case_dir / "documents").iterdir()] == ["ok.pdf"]
