"""BlobStorage: Vercel Blob over its HTTP API, for deployments whose disk is temporary.

Why our own client: a few httpx calls, no extra dependency, and the tests can mock the HTTP
layer exactly. Vercel does not publish the REST API; every request below copies what the
official @vercel/blob SDK sends (github.com/vercel/storage, packages/blob/src, checked
2026-12-15). The file each call follows is named next to it. If Vercel changes the API,
check those files first.

The store should be private: case documents are (synthetic) patient records. Every
request, reads included, carries the read-write token as a Bearer header; the token is a
SecretStr and never appears in an error message.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

import httpx
from pydantic import SecretStr

from priorauth.storage.base import StorageError, documents_prefix, packet_prefix, safe_part

DEFAULT_API_URL = "https://vercel.com/api/blob"  # helpers.ts: getApiUrl()
API_VERSION = "13"  # api.ts: BLOB_API_VERSION; internal to the SDK, sent as x-api-version
DELETE_BATCH = 100


class BlobStorage:
    def __init__(
        self,
        token: SecretStr | str,
        *,
        client: httpx.Client | None = None,
        base_url: str = DEFAULT_API_URL,
        access: str = "private",
        timeout: float = 30.0,
    ):
        self._token = token if isinstance(token, SecretStr) else SecretStr(token)
        if not self._token.get_secret_value():
            raise StorageError("BLOB_READ_WRITE_TOKEN is empty", "missing_token")
        self._client = client or httpx.Client(timeout=timeout)
        self._base = base_url.rstrip("/")
        self._access = access

    # --- HTTP -----------------------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        token = self._token.get_secret_value()
        headers = {"authorization": f"Bearer {token}", "x-api-version": API_VERSION}
        # helpers.ts: the store id is the 4th "_"-separated part of vercel_blob_rw_<id>_<secret>
        parts = token.split("_")
        if len(parts) > 3 and parts[3]:
            headers["x-vercel-blob-store-id"] = parts[3]
        return headers

    def _send(self, op: str, method: str, url: str, **kwargs) -> httpx.Response:
        headers = {**self._headers(), **kwargs.pop("headers", {})}
        try:
            return self._client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as e:  # type only: a message could echo request details
            raise StorageError(f"blob {op} failed: {type(e).__name__}", "network_error") from None

    @staticmethod
    def _error_code(response: httpx.Response) -> str:
        # api.ts: errors are {"error": {"code": ..., "message": ...}}
        try:
            return str(response.json()["error"]["code"])
        except Exception:
            return "not_found" if response.status_code == 404 else f"http_{response.status_code}"

    def _check(self, op: str, response: httpx.Response) -> httpx.Response:
        if response.status_code >= 400:
            code = self._error_code(response)
            raise StorageError(f"blob {op} failed: {code}", code)
        return response

    def _put(self, pathname: str, data: bytes, content_type: str | None) -> str:
        # put.ts / put-helpers.ts: PUT {api}/?pathname=..., raw body, options as headers
        headers = {
            "x-vercel-blob-access": self._access,
            "x-add-random-suffix": "0",  # keep our own key layout
            "x-allow-overwrite": "1",  # preparing a case again replaces its packet
        }
        if content_type:
            headers["x-content-type"] = content_type
        url = f"{self._base}/?pathname={quote(pathname, safe='/')}"
        r = self._check("put", self._send("put", "PUT", url, content=data, headers=headers))
        return str(r.json()["url"])

    def _list(self, prefix: str) -> list[dict]:
        # list.ts: GET {api}?prefix=&cursor=; follow cursor while hasMore
        blobs: list[dict] = []
        cursor: str | None = None
        while True:
            params = {"prefix": prefix, **({"cursor": cursor} if cursor else {})}
            r = self._check("list", self._send("list", "GET", self._base, params=params))
            body = r.json()
            blobs.extend(body.get("blobs", []))
            cursor = body.get("cursor")
            if not body.get("hasMore") or not cursor:
                return blobs

    def _head(self, pathname: str) -> dict | None:
        # head.ts: GET {api}?url=<url or pathname> (GET, not HEAD, so the body is readable)
        r = self._send("head", "GET", self._base, params={"url": pathname})
        if r.status_code == 404 or (r.status_code >= 400 and self._error_code(r) == "not_found"):
            return None
        return self._check("head", r).json()

    def _download(self, url: str) -> bytes | None:
        # get.ts: GET the blob's own URL with the Bearer header; 404 = missing
        r = self._send("download", "GET", url)
        if r.status_code == 404:
            return None
        return self._check("download", r).content

    def _delete(self, urls: list[str]) -> None:
        # del.ts: POST {api}/delete with {"urls": [...]}
        for i in range(0, len(urls), DELETE_BATCH):
            body = {"urls": urls[i : i + DELETE_BATCH]}
            self._check("delete", self._send("delete", "POST", f"{self._base}/delete", json=body))

    # --- Storage ----------------------------------------------------------------------

    def save_document(
        self, case_id: str, name: str, data: bytes, content_type: str | None = None
    ) -> str:
        return self._put(documents_prefix(case_id) + safe_part(name), data, content_type)

    def _document_blobs(self, case_id: str) -> dict[str, str]:
        prefix = documents_prefix(case_id)
        out = {}
        for b in self._list(prefix):
            name = str(b["pathname"])[len(prefix) :]
            if name and "/" not in name:
                out[name] = str(b["url"])
        return out

    def list_documents(self, case_id: str) -> list[str]:
        return sorted(self._document_blobs(case_id))

    def get_document(self, case_id: str, name: str) -> bytes | None:
        meta = self._head(documents_prefix(case_id) + safe_part(name))
        return None if meta is None else self._download(str(meta["url"]))

    def download_case_to(self, case_id: str, tmp_dir: Path) -> Path:
        case_dir = Path(tmp_dir) / safe_part(case_id, "case id")
        target = case_dir / "documents"
        target.mkdir(parents=True, exist_ok=True)
        for name, url in sorted(self._document_blobs(case_id).items()):
            data = self._download(url)
            if data is not None:
                (target / safe_part(name)).write_bytes(data)  # never trust a listed name
        return case_dir

    def save_packet_files(self, case_id: str, files: dict[str, bytes]) -> str:
        prefix = packet_prefix(case_id)
        names = [safe_part(n) for n in files]  # check every name before writing any
        for name in names:
            content_type = "application/json" if name.endswith(".json") else "text/plain"
            self._put(prefix + name, files[name], content_type)
        return prefix

    def get_packet_file(self, case_id: str, name: str) -> bytes | None:
        meta = self._head(packet_prefix(case_id) + safe_part(name))
        return None if meta is None else self._download(str(meta["url"]))

    def delete_case(self, case_id: str) -> None:
        urls = [
            str(b["url"])
            for prefix in (documents_prefix(case_id), packet_prefix(case_id))
            for b in self._list(prefix)
        ]
        if urls:
            self._delete(urls)
