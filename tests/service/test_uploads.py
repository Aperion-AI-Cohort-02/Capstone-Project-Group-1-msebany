"""Case creation from uploads and sample cases: content checks, limits, random names,
nothing stored on failure, and sample cases that never copy gold files."""

import io
import re
import zipfile
from datetime import date
from pathlib import Path

import pytest

httpx = pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")

from priorauth.service.uploads import (
    MAX_BYTES,
    MAX_FILES,
    BlobUrlFetcher,
    CaseCreationError,
    Upload,
    UploadFetchError,
    create_case,
    create_sample_case,
    is_blob_url,
    sniff,
)
from priorauth.storage import LocalStorage
from priorauth.storage.db import Database

CASES = Path(__file__).resolve().parents[2] / "data" / "cases"
DOCS = CASES / "case_001" / "documents"
BLOB = "https://store123.private.blob.vercel-storage.com/uploads/"
GOLD_NAMES = {"gold.json", "sources.json", "clean"}

PDF = (DOCS / "referral_order.pdf").read_bytes()
DOCX = (DOCS / "clinical_note.docx").read_bytes()
PNG = (DOCS / "insurance_card.png").read_bytes()
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 32


def _zip(entry: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(entry, "x")
    return buf.getvalue()


class FakeFetcher:
    def __init__(self, files: dict[str, bytes]):
        self.files = files
        self.fetched: list[str] = []

    def fetch(self, url: str, max_bytes: int) -> bytes:
        self.fetched.append(url)
        if not is_blob_url(url):
            raise UploadFetchError("invalid_url")
        if url not in self.files:
            raise UploadFetchError("upload_not_found")
        return self.files[url][: max_bytes + 1]


@pytest.fixture
def storage(tmp_path):
    return LocalStorage(tmp_path / "runs", tmp_path / "cases")


@pytest.fixture
def db():
    d = Database("sqlite://")
    d.create_all()
    return d


def _uploads(**files: bytes) -> tuple[list[Upload], FakeFetcher]:
    fetcher = FakeFetcher({BLOB + n: data for n, data in files.items()})
    return [Upload(BLOB + n, n) for n in files], fetcher


def _all_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*")] if root.exists() else []


# --- sniff ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "ext"),
    [(PDF, ".pdf"), (DOCX, ".docx"), (PNG, ".png"), (JPEG, ".jpg")],
)
def test_sniff_accepts_the_four_types(data, ext):
    assert sniff(data)[0] == ext


@pytest.mark.parametrize(
    "data",
    [
        b"\x00\x00\x00\x18ftypheic" + b"\x00" * 16,  # HEIC photo
        b"<html><script>alert(1)</script></html>",  # HTML named .pdf
        _zip("xl/workbook.xml"),  # xlsx is a zip, but not a Word document
        b"PK\x03\x04 not really a zip",
        b"",
        b"MZ\x90\x00",  # Windows executable
    ],
)
def test_sniff_rejects_everything_else(data):
    assert sniff(data) is None


# --- create_case ------------------------------------------------------------------------


def test_happy_path_stores_random_names_and_rows(storage, db, tmp_path):
    uploads, fetcher = _uploads(
        **{"referral order.pdf": PDF, "note.docx": DOCX, "card.png": PNG, "photo.jpeg": JPEG}
    )
    case_id = create_case(uploads, as_of=date(2026, 12, 1), storage=storage, db=db, fetcher=fetcher)
    assert re.fullmatch(r"case_[0-9a-f]{12}", case_id)

    stored = storage.list_documents(case_id)
    assert len(stored) == 4
    assert all(re.fullmatch(r"[0-9a-f]{16}\.(pdf|docx|png|jpg)", n) for n in stored)
    by_type = {Path(n).suffix: storage._docs(case_id) / n for n in stored}
    assert by_type[".pdf"].read_bytes() == PDF and by_type[".jpg"].read_bytes() == JPEG

    case = db.get_case(case_id)
    assert case["status"] == "new" and case["as_of"] == date(2026, 12, 1)
    rows = db.list_documents(case_id)
    assert sorted(r["name"] for r in rows) == stored
    assert sorted(r["original_name"] for r in rows) == [
        "card.png",
        "note.docx",
        "photo.jpeg",
        "referral order.pdf",
    ]
    assert {r["content_type"] for r in rows} >= {"application/pdf", "image/jpeg"}


def test_two_cases_get_different_ids(storage, db):
    uploads, fetcher = _uploads(**{"a.pdf": PDF})
    a = create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    b = create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert a != b and db.get_case(a)["as_of"] is None


@pytest.mark.parametrize(("n", "code"), [(0, "too_few_files"), (MAX_FILES + 1, "too_many_files")])
def test_file_count_is_checked_before_any_download(storage, db, n, code):
    uploads, fetcher = _uploads(**{f"f{i}.pdf": PDF for i in range(n)})
    with pytest.raises(CaseCreationError) as e:
        create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert (e.value.status, e.value.code) == (422, code)
    assert fetcher.fetched == []


def test_ten_files_are_allowed(storage, db):
    uploads, fetcher = _uploads(**{f"f{i}.pdf": PDF for i in range(MAX_FILES)})
    case_id = create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert len(storage.list_documents(case_id)) == MAX_FILES


def test_too_large_is_413(storage, db):
    big = b"%PDF-" + b"0" * MAX_BYTES
    uploads, fetcher = _uploads(**{"big.pdf": big})
    with pytest.raises(CaseCreationError) as e:
        create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert (e.value.status, e.value.code) == (413, "file_too_large")
    assert "big.pdf" in e.value.message


def test_exactly_ten_mb_is_allowed(storage, db):
    uploads, fetcher = _uploads(**{"max.pdf": b"%PDF-" + b"0" * (MAX_BYTES - 5)})
    case_id = create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert len(storage.list_documents(case_id)) == 1


def test_unsupported_type_is_415_with_a_helpful_message(storage, db):
    uploads, fetcher = _uploads(**{"insurance_card.heic": b"\x00\x00\x00\x18ftypheic"})
    with pytest.raises(CaseCreationError) as e:
        create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert (e.value.status, e.value.code) == (415, "unsupported_type")
    assert e.value.message == (
        "The file insurance_card.heic is not supported. Please upload PDF, DOCX, PNG or JPG."
    )


def test_extension_does_not_matter_only_content(storage, db):
    uploads, fetcher = _uploads(**{"report.pdf": b"<html>hello</html>"})
    with pytest.raises(CaseCreationError) as e:
        create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert e.value.status == 415


@pytest.mark.parametrize(
    "url",
    [
        "http://store123.private.blob.vercel-storage.com/a.pdf",  # not https
        "https://evil.example.com/a.pdf",
        "https://blob.vercel-storage.com.evil.com/a.pdf",
        "https://user:pw@store123.private.blob.vercel-storage.com/a.pdf",
        "https://store123.private.blob.vercel-storage.com:8443/a.pdf",
        "file:///etc/passwd",
        "not a url",
    ],
)
def test_foreign_urls_are_422(storage, db, url):
    fetcher = FakeFetcher({url: PDF})
    with pytest.raises(CaseCreationError) as e:
        create_case([Upload(url, "a.pdf")], as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert (e.value.status, e.value.code) == (422, "invalid_url")


def test_missing_upload_is_422(storage, db):
    fetcher = FakeFetcher({})
    with pytest.raises(CaseCreationError) as e:
        create_case(
            [Upload(BLOB + "gone.pdf", "gone.pdf")],
            as_of=None,
            storage=storage,
            db=db,
            fetcher=fetcher,
        )
    assert (e.value.status, e.value.code) == (422, "upload_not_found")


@pytest.mark.parametrize("name", ["", "   ", "x" * 256, "bad\x00name.pdf"])
def test_bad_original_names_are_422(storage, db, name):
    fetcher = FakeFetcher({BLOB + "a": PDF})
    with pytest.raises(CaseCreationError) as e:
        create_case([Upload(BLOB + "a", name)], as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert (e.value.status, e.value.code) == (422, "invalid_request")


def test_original_name_is_never_a_path(storage, db, tmp_path):
    uploads = [Upload(BLOB + "a", "../../etc/passwd.pdf"), Upload(BLOB + "b", "C:\\x\\y.pdf")]
    fetcher = FakeFetcher({BLOB + "a": PDF, BLOB + "b": PDF})
    case_id = create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert sorted(r["original_name"] for r in db.list_documents(case_id)) == [
        "passwd.pdf",
        "y.pdf",
    ]
    assert not (tmp_path / "etc").exists()


def test_one_bad_file_stores_nothing(storage, db, tmp_path):
    uploads, fetcher = _uploads(**{"a.pdf": PDF, "b.png": PNG, "c.exe": b"MZ\x90\x00"})
    with pytest.raises(CaseCreationError):
        create_case(uploads, as_of=None, storage=storage, db=db, fetcher=fetcher)
    assert _all_files(tmp_path / "cases") == []
    assert db.list_cases() == []


def test_storage_failure_cleans_up(storage, db, tmp_path):
    class Broken(LocalStorage):
        calls = 0

        def save_document(self, *args, **kwargs):
            Broken.calls += 1
            if Broken.calls == 2:
                raise RuntimeError("disk full")
            return super().save_document(*args, **kwargs)

    broken = Broken(tmp_path / "runs", tmp_path / "cases")
    uploads, fetcher = _uploads(**{"a.pdf": PDF, "b.pdf": PDF})
    with pytest.raises(RuntimeError):
        create_case(uploads, as_of=None, storage=broken, db=db, fetcher=fetcher)
    assert [p for p in _all_files(tmp_path / "cases") if p.is_file()] == []


def test_works_without_a_database(storage):
    uploads, fetcher = _uploads(**{"a.pdf": PDF})
    case_id = create_case(uploads, as_of=None, storage=storage, db=None, fetcher=fetcher)
    assert len(storage.list_documents(case_id)) == 1


# --- BlobUrlFetcher ---------------------------------------------------------------------


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetcher_sends_the_token_and_returns_bytes():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=PDF)

    f = BlobUrlFetcher("vercel_blob_rw_store123_secret", client=_client(handler))
    assert f.fetch(BLOB + "a.pdf", MAX_BYTES) == PDF
    assert seen[0].headers["authorization"] == "Bearer vercel_blob_rw_store123_secret"


def test_fetcher_stops_reading_past_the_limit():
    served = []

    def chunks():
        for _ in range(100):
            served.append(1)
            yield b"x" * 1024

    f = BlobUrlFetcher("t", client=_client(lambda r: httpx.Response(200, content=chunks())))
    data = f.fetch(BLOB + "big.pdf", 4096)
    assert len(data) == 4097
    assert len(served) < 100


def test_fetcher_refuses_other_hosts_without_a_request():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, content=PDF)

    f = BlobUrlFetcher("secret-token", client=_client(handler))
    with pytest.raises(UploadFetchError) as e:
        f.fetch("https://evil.example.com/a.pdf", MAX_BYTES)
    assert e.value.code == "invalid_url" and seen == []


@pytest.mark.parametrize("status", [301, 403, 404, 500])
def test_fetcher_errors_are_not_found(status):
    f = BlobUrlFetcher("t", client=_client(lambda r: httpx.Response(status)))
    with pytest.raises(UploadFetchError) as e:
        f.fetch(BLOB + "a.pdf", MAX_BYTES)
    assert e.value.code == "upload_not_found"


def test_fetcher_network_error_hides_details():
    def handler(request):
        raise httpx.ConnectError("secret-token in message")

    f = BlobUrlFetcher("secret-token", client=_client(handler))
    with pytest.raises(UploadFetchError) as e:
        f.fetch(BLOB + "a.pdf", MAX_BYTES)
    assert "secret" not in str(e.value) and e.value.__cause__ is None


# --- sample cases -----------------------------------------------------------------------


@pytest.mark.parametrize("sample", ["case_001", "case_002"])  # case_002 also has clean/
def test_sample_copies_documents_only(storage, db, tmp_path, sample):
    case_id = create_sample_case(sample, as_of=None, storage=storage, db=db, samples_dir=CASES)
    assert case_id != sample
    originals = sorted(p.name for p in (CASES / sample / "documents").iterdir() if p.is_file())
    rows = db.list_documents(case_id)
    assert sorted(r["original_name"] for r in rows) == originals

    copied = _all_files(tmp_path)
    assert len([p for p in copied if p.is_file()]) == len(originals)
    assert not any(p.name in GOLD_NAMES for p in copied)
    gold = (CASES / sample / "gold.json").read_bytes()
    assert all(p.read_bytes() != gold for p in copied if p.is_file())
    assert all(r["original_name"] not in GOLD_NAMES for r in rows)


def test_sample_never_opens_gold_files(storage, db, monkeypatch):
    opened = []
    real_open = Path.open

    def spy(self, *args, **kwargs):
        opened.append(self)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", spy)
    monkeypatch.setattr(Path, "read_bytes", lambda self: opened.append(self) or b"")
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: opened.append(self) or "")
    create_sample_case("case_002", as_of=None, storage=storage, db=db, samples_dir=CASES)
    assert opened and all(p.parent.name == "documents" for p in opened)


def test_sample_ignores_extra_files_outside_documents(storage, db, tmp_path):
    root = tmp_path / "samples" / "case_999"
    (root / "documents" / "nested").mkdir(parents=True)
    (root / "documents" / "a.pdf").write_bytes(PDF)
    (root / "documents" / "nested" / "gold.json").write_text("{}")
    (root / "gold.json").write_text('{"secret": 1}')
    (root / "sources.json").write_text("{}")
    (root / "clean").mkdir()
    (root / "clean" / "a.pdf").write_bytes(PDF)
    case_id = create_sample_case(
        "case_999", as_of=date(2026, 1, 2), storage=storage, db=db, samples_dir=tmp_path / "samples"
    )
    assert [r["original_name"] for r in db.list_documents(case_id)] == ["a.pdf"]
    assert db.get_case(case_id)["as_of"] == date(2026, 1, 2)


@pytest.mark.parametrize("sample", ["case_404", "../case_001", "case_001/..", "gold", "", None])
def test_unknown_sample_is_422(storage, db, sample):
    with pytest.raises(CaseCreationError) as e:
        create_sample_case(sample, as_of=None, storage=storage, db=db, samples_dir=CASES)
    assert (e.value.status, e.value.code) == (422, "unknown_sample_case")
