"""STAND-IN intake: returns the true facts from gold.json and sources.json.

This exists only so the rest of the pipeline (rules, letter, QA, approval) can run end
to end before the real intake tool is built. It cheats on purpose: it reads the answer
key that the real system must never see. Replace it with the real intake_documents
tool (owner #2), which reads only the files in documents/. Never use it in evaluation.
"""

from __future__ import annotations

import json
from pathlib import Path

from priorauth.schemas import CaseDocument, DocumentType, Fact, GoldCase, SourceRef


def oracle_intake(documents_dir: str | Path) -> tuple[list[CaseDocument], list[Fact]]:
    docs_dir = Path(documents_dir)
    case_dir = docs_dir.parent
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text(encoding="utf-8"))
    sources = json.loads((case_dir / "sources.json").read_text(encoding="utf-8"))

    documents = [
        CaseDocument(
            file=p.name,
            doc_type=gold.document_types.get(p.name, DocumentType.OTHER),
            doc_type_confidence=1.0,
        )
        for p in sorted(docs_dir.iterdir())
        if p.is_file()
    ]
    present = {d.file for d in documents}

    # Conflicting-dates cases: the clinical note states its own values for some facts.
    note_overrides = gold.details.get("note_overrides", {})

    facts: list[Fact] = []
    for name, value in gold.facts.items():
        # One Fact per place the value was written, skipping files that are absent.
        for ref in sources.get(name, []):
            if ref["file"] in present:
                if (name in note_overrides
                        and gold.document_types.get(ref["file"]) is DocumentType.CLINICAL_NOTE):
                    value_here = note_overrides[name]
                else:
                    value_here = value
                facts.append(Fact(name=name, value=value_here, source=SourceRef(**ref),
                                  confidence=1.0))
    return documents, facts
