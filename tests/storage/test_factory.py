"""get_storage chooses the backend from Settings."""

from pathlib import Path

import pytest

pytest.importorskip("pydantic_settings")

from priorauth.config import Settings
from priorauth.storage import LocalStorage, StorageError, get_storage

TOKEN = "vercel_blob_rw_store123_s3cr3tvalue"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("PRIORAUTH_STORAGE", "BLOB_READ_WRITE_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_auto_without_token_is_local(tmp_path):
    store = get_storage(settings(), runs_dir=tmp_path / "r", cases_dir=tmp_path / "c")
    assert isinstance(store, LocalStorage)
    assert store.runs_dir == tmp_path / "r" and store.cases_dir == tmp_path / "c"


def test_local_defaults():
    store = get_storage(settings(storage="local", blob_read_write_token=TOKEN))
    assert isinstance(store, LocalStorage)
    assert store.runs_dir == Path("runs") and store.cases_dir == Path("data/cases")


@pytest.mark.parametrize("choice", ["auto", "blob"])
def test_token_gives_blob(choice):
    pytest.importorskip("httpx")
    from priorauth.storage.blob import BlobStorage

    assert isinstance(
        get_storage(settings(storage=choice, blob_read_write_token=TOKEN)), BlobStorage
    )


def test_blob_without_token_is_a_clear_error():
    with pytest.raises(StorageError, match="BLOB_READ_WRITE_TOKEN"):
        get_storage(settings(storage="blob"))


def test_token_from_env(monkeypatch):
    pytest.importorskip("httpx")
    from priorauth.storage.blob import BlobStorage

    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", TOKEN)
    assert isinstance(get_storage(settings()), BlobStorage)
