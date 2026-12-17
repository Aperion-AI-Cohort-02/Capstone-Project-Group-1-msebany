"""Parse CRHP-RAD-014.md into PolicyClause objects.

A clause is a bullet that starts with a bold clause ID, e.g. "- **C4.2** text...".
Its text runs until the next clause or heading. The search_policy tool indexes these,
and Packet QA uses clause_ids() to reject citations to clauses that do not exist.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from priorauth.schemas import CriterionId, PolicyClause

POLICY_NAME = Path("data") / "policy" / "CRHP-RAD-014.md"
# Source checkout (editable install): the repo's data/ folder. Installed package (the API
# image, Dockerfile.vercel): data/policy next to the working directory (/app).
_REPO_POLICY = Path(__file__).resolve().parents[3] / POLICY_NAME


def _policy_path(repo_path: Path = _REPO_POLICY) -> Path:
    return repo_path if repo_path.is_file() else POLICY_NAME.resolve()


POLICY_PATH = _policy_path()

_CLAUSE_START = re.compile(r"^- \*\*(C[1-7]\.\d+)\*\*\s*(.*)$")


def parse_policy(text: str) -> list[PolicyClause]:
    clauses: list[PolicyClause] = []
    current_id: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if current_id is not None:
            body = " ".join(" ".join(buf).split())
            clauses.append(
                PolicyClause(
                    clause_id=current_id, criterion=CriterionId(current_id.split(".")[0]), text=body
                )
            )

    for line in text.splitlines():
        m = _CLAUSE_START.match(line)
        if m:
            flush()
            current_id, buf = m.group(1), [m.group(2)]
        elif line.startswith("#"):
            flush()
            current_id, buf = None, []
        elif current_id is not None and line.strip():
            buf.append(line.strip())
    flush()
    return clauses


@lru_cache(maxsize=1)
def load_policy(path: Path = POLICY_PATH) -> tuple[PolicyClause, ...]:
    return tuple(parse_policy(path.read_text(encoding="utf-8")))


def clause_ids(path: Path = POLICY_PATH) -> frozenset[str]:
    return frozenset(c.clause_id for c in load_policy(path))
