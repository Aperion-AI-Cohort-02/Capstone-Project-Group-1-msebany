"""LocalStorage: folders on disk, for local development, the CLI and tests.

Packets go to runs_dir/<case_id>/ exactly as save_packet wrote them before this layer
existed, so the review screen's "saved to" path and the existing tests are unchanged.
Documents live in cases_dir/<case_id>/documents/, the layout of data/cases/.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from priorauth.storage.base import safe_part

DEFAULT_RUNS_DIR = Path("runs")
DEFAULT_CASES_DIR = Path("data/cases")


class LocalStorage:
    def __init__(self, runs_dir: Path = DEFAULT_RUNS_DIR, cases_dir: Path = DEFAULT_CASES_DIR):
        self.runs_dir = Path(runs_dir)
        self.cases_dir = Path(cases_dir)

    def _docs(self, case_id: str) -> Path:
        return self.cases_dir / safe_part(case_id, "case id") / "documents"

    def packet_dir(self, case_id: str) -> Path:
        return self.runs_dir / safe_part(case_id, "case id")

    def save_document(
        self, case_id: str, name: str, data: bytes, content_type: str | None = None
    ) -> str:
        path = self._docs(case_id) / safe_part(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def list_documents(self, case_id: str) -> list[str]:
        docs = self._docs(case_id)
        if not docs.is_dir():
            return []
        return sorted(p.name for p in docs.iterdir() if p.is_file())

    def get_document(self, case_id: str, name: str) -> bytes | None:
        path = self._docs(case_id) / safe_part(name)
        return path.read_bytes() if path.is_file() else None

    def download_case_to(self, case_id: str, tmp_dir: Path) -> Path:
        case_dir = Path(tmp_dir) / safe_part(case_id, "case id")
        target = case_dir / "documents"
        target.mkdir(parents=True, exist_ok=True)
        for name in self.list_documents(case_id):
            shutil.copyfile(self._docs(case_id) / name, target / name)
        return case_dir

    def save_packet_files(self, case_id: str, files: dict[str, bytes]) -> str:
        out = self.packet_dir(case_id)
        names = [safe_part(n) for n in files]  # check every name before writing any
        out.mkdir(parents=True, exist_ok=True)
        for name in names:
            (out / name).write_bytes(files[name])
        return str(out)

    def get_packet_file(self, case_id: str, name: str) -> bytes | None:
        path = self.packet_dir(case_id) / safe_part(name)
        return path.read_bytes() if path.is_file() else None

    def delete_case(self, case_id: str) -> None:
        for folder in (self._docs(case_id).parent, self.packet_dir(case_id)):
            shutil.rmtree(folder, ignore_errors=True)
