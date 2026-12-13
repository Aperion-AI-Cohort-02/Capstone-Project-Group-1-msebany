"""What an intake tool is expected to find in a case: the scoring contract for facts.

gold.json keeps each fact's true value even when the document stating it is missing,
and in conflicting-dates cases the clinical note states its own therapy dates
(details["note_overrides"]). So do not score extraction against gold.facts directly.
Score it against expected_facts(): one Fact per place a value is actually written in
documents/, carrying the value as written there and its file/page/line from sources.json.
"""

from __future__ import annotations

import json
from pathlib import Path

from priorauth.schemas import DocumentType, Fact, GoldCase, SourceRef


def expected_facts(case_dir: str | Path) -> list[Fact]:
    """Facts findable in the case's documents, with the value written at each source."""
    case_dir = Path(case_dir)
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text(encoding="utf-8"))
    sources = json.loads((case_dir / "sources.json").read_text(encoding="utf-8"))
    present = {p.name for p in (case_dir / "documents").iterdir() if p.is_file()}
    note_overrides = gold.details.get("note_overrides", {})

    facts: list[Fact] = []
    for name, value in gold.facts.items():
        for ref in sources.get(name, []):
            if ref["file"] not in present:
                continue
            in_note = gold.document_types.get(ref["file"]) is DocumentType.CLINICAL_NOTE
            written = note_overrides[name] if in_note and name in note_overrides else value
            facts.append(Fact(name=name, value=written, source=SourceRef(**ref),
                              confidence=1.0))
    return facts
