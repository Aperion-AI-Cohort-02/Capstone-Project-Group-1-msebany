"""Packet & QA agent, part 2: reject unsupported claims.

Checks every claim in a drafted packet:
  1. it has some support (a fact source or a policy clause);
  2. every policy clause it cites exists in CRHP-RAD-014;
  3. every fact source it cites is a place the intake tool actually found a fact;
  4. every date, diagnosis code and long number in its text matches an extracted fact.
Deterministic, so it also works as the guard on an LLM-drafted letter.
"""

from __future__ import annotations

import contextlib
import re
from datetime import date

from priorauth.policy.loader import clause_ids
from priorauth.schemas import Fact, Packet, QAIssue, QAReport
from priorauth.tracing import traceable

_DATE_US = re.compile(r"\b\d{2}/\d{2}/\d{4}\b")
_DATE_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_ICD10 = re.compile(r"\b[A-TV-Z]\d{2}\.\d{1,4}\b")
_LONG_NUMBER = re.compile(r"\b\d{5,}\b")


def _fact_tokens(facts: list[Fact]) -> set[str]:
    """Every string form a fact value may take in a letter."""
    out: set[str] = set()
    for f in facts:
        values = f.value if isinstance(f.value, list) else [f.value]
        for v in values:
            if v is None:
                continue
            s = str(v)
            out.add(s)
            with contextlib.suppress(ValueError):
                out.add(date.fromisoformat(s).strftime("%m/%d/%Y"))
            out.update(_LONG_NUMBER.findall(s))  # digits inside IDs like CRH448120937
    return out


def _trace_in(inputs: dict) -> dict:
    packet = inputs.get("packet")
    return {
        "claims": len(getattr(packet, "claims", None) or []),
        "facts": len(inputs.get("facts") or []),
        "attempt": inputs.get("attempt"),
        "as_of": inputs.get("as_of"),
    }


def _trace_out(report: QAReport) -> dict:
    # Problems can quote a token of the letter: which claims failed, not why.
    return {
        "passed": report.passed,
        "attempt": report.attempt,
        "issues": len(report.issues),
        "claims_with_issues": sorted({i.claim_index for i in report.issues}),
    }


@traceable(name="packet.qa_check", process_inputs=_trace_in, process_outputs=_trace_out)
def qa_check(
    packet: Packet, facts: list[Fact], attempt: int = 1, as_of: date | None = None
) -> QAReport:
    """`as_of` (the preparation date) is the one allowed date that is not a fact."""
    known_clauses = clause_ids()
    known_sources = {(f.source.file, f.source.page, f.source.line) for f in facts}
    tokens = _fact_tokens(facts)
    if as_of is not None:
        tokens |= {as_of.isoformat(), as_of.strftime("%m/%d/%Y")}
    issues: list[QAIssue] = []

    for i, claim in enumerate(packet.claims):
        if not claim.fact_sources and not claim.policy_clauses:
            issues.append(QAIssue(claim_index=i, problem="claim has no supporting evidence"))
        for clause in claim.policy_clauses:
            if clause not in known_clauses:
                issues.append(QAIssue(claim_index=i, problem=f"cites unknown clause {clause}"))
        for s in claim.fact_sources:
            if (s.file, s.page, s.line) not in known_sources:
                issues.append(
                    QAIssue(
                        claim_index=i, problem=f"cites a source with no extracted fact: {s.label()}"
                    )
                )
        for pattern in (_DATE_US, _DATE_ISO, _ICD10, _LONG_NUMBER):
            for token in pattern.findall(claim.text):
                if token not in tokens:
                    issues.append(
                        QAIssue(
                            claim_index=i, problem=f"'{token}' does not match any extracted fact"
                        )
                    )
        if claim.text not in packet.letter_text:
            issues.append(QAIssue(claim_index=i, problem="claim text is not in the letter"))

    return QAReport(passed=not issues, issues=issues, attempt=attempt)
