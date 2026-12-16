"""Case creation from uploaded files (POST /cases) or from a bundled sample case.

Why the backend checks again: the browser uploads straight to Vercel Blob (Vercel functions
accept at most 4.5 MB per request), so nothing it claims about a file can be trusted. Here
every file is downloaded and checked by content (magic bytes), size and count before any of
it is stored, and stored under a random server-side name, so a user-chosen name never
becomes a path or blob key. The original name is kept only as metadata in the database.

Only the Vercel Blob host is fetched (no requests to other hosts on a caller's behalf), and
a download stops as soon as it passes the size limit.

Sample cases copy the files directly in data/cases/<id>/documents/ and nothing else: never
gold.json, sources.json or clean/. as_of comes from the request, never from gold.json.

No FastAPI here: api/ maps CaseCreationError.status to the HTTP status.
"""

from __future__ import annotations

import contextlib
import io
import re
import secrets
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Protocol
from urllib.parse import urlsplit

from pydantic import SecretStr

from priorauth.storage.base import Storage

if TYPE_CHECKING:  # storage.db imports sqlalchemy; only callers with a database need it
    from priorauth.storage.db import Database

MAX_FILES = 10
MAX_BYTES = 10 * 1024 * 1024
MAX_NAME_LENGTH = 255
BLOB_HOST_SUFFIX = ".blob.vercel-storage.com"
DEFAULT_SAMPLES_DIR = Path("data/cases")
SAMPLE_ID = re.compile(r"case_\d{3}")
ALLOWED = "PDF, DOCX, PNG or JPG"


class CaseCreationError(Exception):
    """A request the backend refuses. status is the HTTP status the API returns; the
    message is shown to the user and names at most the file's original name."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class UploadFetchError(Exception):
    """The fetcher could not get a file. code is invalid_url or upload_not_found."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Upload:
    url: str
    name: str  # the user's original file name: display only


@dataclass(frozen=True)
class _Checked:
    original_name: str
    data: bytes
    ext: str
    content_type: str


class Fetcher(Protocol):
    def fetch(self, url: str, max_bytes: int) -> bytes:
        """The file at url, cut off after max_bytes + 1 bytes (enough to see it is too
        large). Raises UploadFetchError."""
        ...


# --- content checks ---------------------------------------------------------------------


def _is_docx(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return "word/document.xml" in z.namelist()
    except (zipfile.BadZipFile, ValueError):
        return False


def sniff(data: bytes) -> tuple[str, str] | None:
    """(extension, content type) from the file's first bytes, or None if not allowed.
    The name and any claimed content type are ignored."""
    if data.startswith(b"%PDF-"):
        return ".pdf", "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if data.startswith(b"PK\x03\x04") and _is_docx(data):
        return (
            ".docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
    return None


def _display_name(name: str) -> str:
    """The original name's last part, checked; it is never used as a path."""
    base = PurePosixPath(str(name).replace("\\", "/")).name.strip()
    if not base or len(base) > MAX_NAME_LENGTH or any(ord(c) < 32 for c in base):
        raise CaseCreationError(422, "invalid_request", "Every file needs a valid name.")
    return base


def _check(name: str, data: bytes) -> _Checked:
    if len(data) > MAX_BYTES:
        raise CaseCreationError(413, "file_too_large", f"The file {name} is larger than 10 MB.")
    kind = sniff(data)
    if kind is None:
        raise CaseCreationError(
            415,
            "unsupported_type",
            f"The file {name} is not supported. Please upload {ALLOWED}.",
        )
    return _Checked(name, data, kind[0], kind[1])


def _check_count(n: int) -> None:
    if n < 1:
        raise CaseCreationError(422, "too_few_files", "Please add at least one file.")
    if n > MAX_FILES:
        raise CaseCreationError(
            422, "too_many_files", f"Please add at most {MAX_FILES} files (got {n})."
        )


# --- fetching uploads -------------------------------------------------------------------


def is_blob_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and host.endswith(BLOB_HOST_SUFFIX)
        and not parts.username
        and not parts.password
        and port in (None, 443)
    )


class BlobUrlFetcher:
    """Downloads client uploads from Vercel Blob (private store: Bearer token)."""

    def __init__(self, token: SecretStr | str | None, *, client=None, timeout: float = 30.0):
        if isinstance(token, str):
            token = SecretStr(token)
        self._token = token
        if client is None:
            import httpx  # only when uploads are fetched

            client = httpx.Client(timeout=timeout)
        self._client = client

    def fetch(self, url: str, max_bytes: int) -> bytes:
        if not is_blob_url(url):
            raise UploadFetchError("invalid_url")
        headers = {}
        if self._token is not None and self._token.get_secret_value():
            headers["authorization"] = f"Bearer {self._token.get_secret_value()}"
        try:
            # Redirects are not followed (httpx default), so the host check holds.
            with self._client.stream("GET", url, headers=headers) as r:
                if r.status_code != 200:
                    raise UploadFetchError("upload_not_found")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        return bytes(buf[: max_bytes + 1])
                return bytes(buf)
        except UploadFetchError:
            raise
        except Exception:  # network errors; a message could echo request details
            raise UploadFetchError("upload_not_found") from None


# --- creating cases ---------------------------------------------------------------------


def new_case_id() -> str:
    return f"case_{secrets.token_hex(6)}"


def _store(
    checked: list[_Checked], as_of: date | None, storage: Storage, db: Database | None
) -> str:
    case_id = new_case_id()
    try:
        for c in checked:
            name = f"{secrets.token_hex(8)}{c.ext}"
            key = storage.save_document(case_id, name, c.data, c.content_type)
            if db is not None:
                db.add_document(
                    case_id,
                    name,
                    key,
                    len(c.data),
                    c.content_type,
                    original_name=c.original_name,
                )
        if db is not None:
            db.upsert_case(case_id, as_of=as_of, status="new")
    except Exception:
        with contextlib.suppress(Exception):  # keep the original error
            storage.delete_case(case_id)
        raise
    return case_id


def create_case(
    uploads: list[Upload],
    *,
    as_of: date | None,
    storage: Storage,
    db: Database | None,
    fetcher: Fetcher,
) -> str:
    """Check every upload, then store them all under a new case id; returns the id.
    Nothing is stored when any file fails."""
    _check_count(len(uploads))
    names = [_display_name(u.name) for u in uploads]
    checked = []
    for upload, name in zip(uploads, names, strict=True):
        try:
            data = fetcher.fetch(upload.url, MAX_BYTES)
        except UploadFetchError as e:
            if e.code == "invalid_url":
                raise CaseCreationError(
                    422, "invalid_url", f"The file {name} does not come from our upload store."
                ) from None
            raise CaseCreationError(
                422,
                "upload_not_found",
                f"The file {name} could not be read. Please upload it again.",
            ) from None
        checked.append(_check(name, data))
    return _store(checked, as_of, storage, db)


def sample_documents(sample_id: str, samples_dir: Path = DEFAULT_SAMPLES_DIR) -> list[Path]:
    """The files directly in <samples_dir>/<id>/documents/, sorted. Nothing else of the
    sample case folder (gold.json, sources.json, clean/) is ever listed."""
    if not isinstance(sample_id, str) or not SAMPLE_ID.fullmatch(sample_id):
        raise CaseCreationError(422, "unknown_sample_case", "Unknown sample case.")
    docs = Path(samples_dir) / sample_id / "documents"
    if not docs.is_dir():
        raise CaseCreationError(422, "unknown_sample_case", f"Unknown sample case {sample_id}.")
    return sorted(p for p in docs.iterdir() if p.is_file())


def create_sample_case(
    sample_id: str,
    *,
    as_of: date | None,
    storage: Storage,
    db: Database | None,
    samples_dir: Path = DEFAULT_SAMPLES_DIR,
) -> str:
    """A new case (new id, so the sample itself is never overwritten) holding copies of a
    sample case's documents, with the same checks as uploads."""
    files = sample_documents(sample_id, samples_dir)
    _check_count(len(files))
    checked = []
    for p in files:
        with p.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
        checked.append(_check(p.name, data))
    return _store(checked, as_of, storage, db)
