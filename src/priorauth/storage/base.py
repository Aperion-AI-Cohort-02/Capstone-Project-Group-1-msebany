"""The Storage protocol: where case documents and approved packets are kept.

Why: on Vercel the disk is temporary (only /tmp, wiped between invocations), so files that
must outlive a request go to Vercel Blob; locally and in tests they go to folders. Code
above this layer (the graph's save_packet, the service, the API) only sees this protocol.

Both backends use the same logical layout:
    cases/<case_id>/documents/<name>   uploaded case documents
    runs/<case_id>/<name>              an approved packet (letter.txt, packet.json, ...)

Case ids and file names are checked before they become paths or blob keys, so a value
like "../x" can never leave its folder or prefix.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol, runtime_checkable

_SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class StorageError(RuntimeError):
    """A storage operation failed. The message never contains a token or file contents."""

    def __init__(self, message: str, code: str = "storage_error"):
        super().__init__(message)
        self.code = code


def safe_part(value: str, what: str = "name") -> str:
    """value if it is a single safe path component, else ValueError."""
    if not isinstance(value, str) or not _SAFE.fullmatch(value) or ".." in value:
        raise ValueError(f"invalid {what}: {value!r}")
    return value


def documents_prefix(case_id: str) -> str:
    return f"cases/{safe_part(case_id, 'case id')}/documents/"


def packet_prefix(case_id: str) -> str:
    return f"runs/{safe_part(case_id, 'case id')}/"


@runtime_checkable
class Storage(Protocol):
    def save_document(
        self, case_id: str, name: str, data: bytes, content_type: str | None = None
    ) -> str:
        """Store one case document; returns where it was stored (path or URL)."""
        ...

    def list_documents(self, case_id: str) -> list[str]:
        """The case's document file names, sorted. Empty if the case has none."""
        ...

    def get_document(self, case_id: str, name: str) -> bytes | None:
        """One stored case document, or None if it does not exist (the evidence viewer)."""
        ...

    def download_case_to(self, case_id: str, tmp_dir: Path) -> Path:
        """Copy the case's documents to tmp_dir/<case_id>/documents/ and return
        tmp_dir/<case_id>: the folder shape intake reads."""
        ...

    def save_packet_files(self, case_id: str, files: dict[str, bytes]) -> str:
        """Store an approved packet's files; returns its location (folder or prefix).
        Called only by the graph's save_packet node, after an approved decision."""
        ...

    def get_packet_file(self, case_id: str, name: str) -> bytes | None:
        """One saved packet file, or None if it does not exist."""
        ...

    def delete_case(self, case_id: str) -> None:
        """Remove the case's documents and saved packet. Missing files are not an error."""
        ...
