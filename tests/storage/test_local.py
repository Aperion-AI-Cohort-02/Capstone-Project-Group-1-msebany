"""LocalStorage: folders on disk with the same layout the graph has always written."""

import pytest

from priorauth.storage import LocalStorage, Storage


@pytest.fixture
def store(tmp_path):
    return LocalStorage(runs_dir=tmp_path / "runs", cases_dir=tmp_path / "cases")


def test_is_a_storage(store):
    assert isinstance(store, Storage)


def test_documents_round_trip(store, tmp_path):
    assert store.list_documents("case_001") == []
    where = store.save_document("case_001", "referral.pdf", b"%PDF-1", "application/pdf")
    store.save_document("case_001", "clinical_note.docx", b"docx")
    assert where == str(tmp_path / "cases" / "case_001" / "documents" / "referral.pdf")
    assert store.list_documents("case_001") == ["clinical_note.docx", "referral.pdf"]


def test_get_document(store):
    store.save_document("case_001", "referral.pdf", b"%PDF-1")
    assert store.get_document("case_001", "referral.pdf") == b"%PDF-1"
    assert store.get_document("case_001", "missing.pdf") is None
    assert store.get_document("case_404", "referral.pdf") is None


def test_download_case_to_gives_the_folder_intake_reads(store, tmp_path):
    store.save_document("case_001", "referral.pdf", b"%PDF-1")
    case_dir = store.download_case_to("case_001", tmp_path / "tmp")
    assert case_dir == tmp_path / "tmp" / "case_001"
    assert (case_dir / "documents" / "referral.pdf").read_bytes() == b"%PDF-1"


def test_download_of_a_case_without_documents_is_an_empty_folder(store, tmp_path):
    case_dir = store.download_case_to("case_009", tmp_path / "tmp")
    assert list((case_dir / "documents").iterdir()) == []


def test_packet_files_round_trip(store, tmp_path):
    files = {"letter.txt": b"CPT 72148", "packet.json": b"{}"}
    where = store.save_packet_files("case_001", files)
    assert where == str(tmp_path / "runs" / "case_001")
    assert {p.name for p in (tmp_path / "runs" / "case_001").iterdir()} == set(files)
    assert store.get_packet_file("case_001", "letter.txt") == b"CPT 72148"
    assert store.get_packet_file("case_001", "approval.json") is None
    assert store.get_packet_file("case_002", "letter.txt") is None


def test_saving_a_packet_again_overwrites(store):
    store.save_packet_files("case_001", {"letter.txt": b"old"})
    store.save_packet_files("case_001", {"letter.txt": b"new"})
    assert store.get_packet_file("case_001", "letter.txt") == b"new"


def test_delete_case_removes_documents_and_packet(store, tmp_path):
    store.save_document("case_001", "referral.pdf", b"x")
    store.save_packet_files("case_001", {"letter.txt": b"x"})
    store.save_document("case_002", "referral.pdf", b"y")
    store.delete_case("case_001")
    assert store.list_documents("case_001") == []
    assert store.get_packet_file("case_001", "letter.txt") is None
    assert store.list_documents("case_002") == ["referral.pdf"]
    store.delete_case("case_001")  # deleting twice is fine


@pytest.mark.parametrize("bad", ["../x", "..", "a/b", "a\\b", "", ".hidden", "x..y", "c:x"])
def test_unsafe_ids_and_names_are_rejected(store, tmp_path, bad):
    with pytest.raises(ValueError):
        store.save_document(bad, "ok.pdf", b"x")
    with pytest.raises(ValueError):
        store.save_document("case_001", bad, b"x")
    with pytest.raises(ValueError):
        store.save_packet_files("case_001", {"letter.txt": b"x", bad: b"x"})
    with pytest.raises(ValueError):
        store.get_packet_file(bad, "letter.txt")
    with pytest.raises(ValueError):
        store.delete_case(bad)
    # nothing was written, not even the valid file next to the bad one
    assert not (tmp_path / "runs").exists()
