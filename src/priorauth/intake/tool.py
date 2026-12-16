"""intake_documents: the real intake tool (replaces intake.oracle).

Reads only the regular files directly inside a case's documents/ folder. For each file:
read its text (OCR when needed), classify its type from the text, extract facts by rules,
then, when Gemini credentials exist, ask Gemini for the facts the rules missed.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from priorauth.intake import text as text_mod
from priorauth.intake.classify import classify
from priorauth.intake.llm import credentials_available, fill_gaps, gaps
from priorauth.intake.rules import extract_rules
from priorauth.schemas import CaseDocument, Fact
from priorauth.tracing import facts_summary, file_name, traceable


@dataclass
class IntakeStats:
    files: int = 0
    ocr_files: int = 0
    llm_calls: int = 0
    llm_facts: int = 0
    llm_dropped: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


def _trace_in(inputs: dict) -> dict:
    folder = Path(str(inputs.get("documents_dir")))
    return {"case": file_name(folder.parent), "use_llm": inputs.get("use_llm")}


def _trace_out(out) -> dict:
    documents, facts, stats = out
    return {
        "documents": [
            {"file": d.file, "doc_type": d.doc_type.value, "confidence": d.doc_type_confidence}
            for d in documents
        ],
        **facts_summary(facts),
        "stats": asdict(stats),
    }


@traceable(name="intake.run", run_type="tool", process_inputs=_trace_in, process_outputs=_trace_out)
def intake_with_stats(
    documents_dir: str | Path, use_llm: bool | Literal["auto"] = "auto", client=None
) -> tuple[list[CaseDocument], list[Fact], IntakeStats]:
    folder = Path(documents_dir)
    if folder.name != "documents" or not folder.is_dir():
        raise ValueError(f"intake reads a case's documents/ folder, got {folder}")
    llm_on = credentials_available() if use_llm == "auto" else bool(use_llm)
    stats = IntakeStats()
    started = time.perf_counter()
    documents: list[CaseDocument] = []
    facts: list[Fact] = []
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        doc = text_mod.read_document(path)  # OCR cache: text_mod.ocr_cache_dir()
        doc_type, confidence = classify(doc)
        found = extract_rules(doc, doc_type)
        if llm_on and gaps(doc_type, found) and doc.lines:
            res = fill_gaps(doc, doc_type, found, client=client)
            stats.llm_calls += 1
            stats.llm_facts += len(res.facts)
            stats.llm_dropped += len(res.dropped)
            stats.input_tokens += res.input_tokens
            stats.output_tokens += res.output_tokens
            found += res.facts
        stats.files += 1
        stats.ocr_files += any(ln.ocr for ln in doc.lines)
        documents.append(
            CaseDocument(
                file=path.name,
                doc_type=doc_type,
                doc_type_confidence=round(confidence, 4),
                is_scan=doc.is_scan,
                page_count=doc.page_count,
                text=doc.text or None,
            )
        )
        facts += found
    stats.seconds = time.perf_counter() - started
    return documents, facts, stats


def intake_documents(
    documents_dir: str | Path, use_llm: bool | Literal["auto"] = "auto"
) -> tuple[list[CaseDocument], list[Fact]]:
    """The IntakeFn the agent graph calls: (documents, facts) for one case."""
    documents, facts, _ = intake_with_stats(documents_dir, use_llm=use_llm)
    return documents, facts
