"""Storage for case documents and approved packets (see base.py for why).

get_storage() picks the backend from Settings.storage: "local" folders, Vercel "blob", or
"auto" (blob when BLOB_READ_WRITE_TOKEN is set, else local). Entry points call it; library
code and tests pass a Storage explicitly, so a token in a developer's .env can never send
test data to a real store.
"""

from __future__ import annotations

from pathlib import Path

from priorauth.config import Settings, get_settings
from priorauth.storage.base import Storage, StorageError
from priorauth.storage.local import DEFAULT_CASES_DIR, DEFAULT_RUNS_DIR, LocalStorage

__all__ = ["LocalStorage", "Storage", "StorageError", "get_storage", "open_database"]


def get_storage(
    settings: Settings | None = None,
    *,
    runs_dir: Path | None = None,
    cases_dir: Path | None = None,
) -> Storage:
    """The configured storage. runs_dir and cases_dir apply to local storage only."""
    s = settings or get_settings()
    token = s.blob_read_write_token
    use_blob = s.storage == "blob" or (s.storage == "auto" and token is not None)
    if use_blob:
        if token is None or not token.get_secret_value():
            raise StorageError(
                "PRIORAUTH_STORAGE=blob needs BLOB_READ_WRITE_TOKEN", "missing_token"
            )
        from priorauth.storage.blob import BlobStorage  # httpx only when blob is used

        return BlobStorage(token)
    return LocalStorage(runs_dir or DEFAULT_RUNS_DIR, cases_dir or DEFAULT_CASES_DIR)


def open_database(settings: Settings | None = None):
    """The run-metadata Database from DATABASE_URL, or None when it is unset.

    Imports storage.db (and so sqlalchemy) only when a database is configured, so the CLI
    and the review screen work on installs without it."""
    s = settings or get_settings()
    if s.database_url is None or not s.database_url.get_secret_value():
        return None
    from priorauth.storage.db import get_database

    return get_database(s)
