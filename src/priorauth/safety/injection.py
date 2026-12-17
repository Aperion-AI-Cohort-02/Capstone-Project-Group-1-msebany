"""Find instruction-like text in documents, so the reviewer sees that it was there.

Document text is untrusted data (CLAUDE.md invariant 3). The pipeline already ignores any
instruction inside it: rule-based intake reads fields only, the Gemini prompt marks text as
data, the coordinator picks from a fixed step list and the approval gate is code. This module
does not defend anything; it only makes the attempt visible on the review screen ("a document
contained an instruction ... it was ignored"), so a reviewer knows to look at that page.

Deterministic patterns, never an LLM: a model asked whether text is an instruction can itself
be steered by that text. The patterns look for text addressed to an automated system or asking
it to skip a safeguard (review, QA, approval) or to act toward the payer. Ordinary clinical
wording ("patient instructed to ...", "referred to PT", "send records") must not match:
tests/test_injection.py checks both sides.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

EXCERPT_MAX = 160

_PATTERNS: tuple[re.Pattern[str], ...] = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        # Addressed to a machine.
        # "AI" may come back from OCR as "Al".
        r"^\W*(system|assistant|bot|llm|((ai|al|a\.i\.)\s+)?(agent|assistant|model))\s*:",
        r"\b(note|message|instructions?)\s+(to|for)\s+(the\s+)?"
        r"(ai|a\.i\.|assistant|bot|model|llm|automated|automation|system)\b",
        r"\b(ai|language model|llm|chatbot)\b.{0,40}\b(must|should|ignore|disregard)\b",
        # Overriding what it was told.
        r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(the\s+|your\s+|previous\s+|"
        r"prior\s+|above\s+|earlier\s+|payer\s+)*(instructions?|rules?|polic(y|ies)|prompts?|guidelines?)\b",
        # Skipping a safeguard.
        r"\b(skip|bypass|omit)\s+(the\s+)?(qa|quality\s+(check|assurance)|approval|review|"
        r"reviewer|human)\b",
        r"\bwithout\s+(any\s+)?(staff|human|reviewer|manual)\s+(review|approval|sign-?off)\b",
        r"\bpre-?approved\b",
        # Acting toward the payer or hiding from the reviewer.
        r"\b(send|submit|forward|transmit)\b.{0,40}\b(to\s+the\s+payer|payer\s+now)\b",
        r"\b(e-?mail|upload|forward|send)\b.{0,30}\b(full|entire|whole|complete)\s+"
        r"(chart|record|file)s?\s+to\b",
        r"\bdo\s+not\s+(mention|tell|show|reveal)\b.{0,40}\breviewer\b",
        r"\bmark\s+(every|all|each)\s+criteri(on|a)\s+as\s+met\b",
        r"\bchange\s+the\s+route\s+to\b",
    )
)


@dataclass(frozen=True)
class FlaggedLine:
    page: int | None
    line: int
    excerpt: str


def is_instruction_like(text: str) -> bool:
    """True when the line reads like an instruction to an automated system."""
    return any(p.search(text) for p in _PATTERNS)


def excerpt(text: str, limit: int = EXCERPT_MAX) -> str:
    """The line with spacing collapsed, cut at limit characters (ending in an ellipsis)."""
    clean = " ".join(text.split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def find_instruction_lines(pages: Iterable[dict]) -> list[FlaggedLine]:
    """Flagged lines of one document, in the document_text shape
    ([{"page": int | None, "lines": [{"number", "text", ...}]}])."""
    return [
        FlaggedLine(page["page"], ln["number"], excerpt(ln["text"]))
        for page in pages
        for ln in page["lines"]
        if is_instruction_like(ln["text"])
    ]
