"""Turn text written in a document into fact values in gold.json's formats, and check them.

Shared by the rule extractor and the Gemini layer, so both accept exactly the same values.
A value that cannot be parsed or fails its check is rejected (normalize returns ok=False):
intake leaves the fact out rather than guess.
"""

from __future__ import annotations

import re
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from priorauth.rules.engine import npi_is_valid
from priorauth.schemas import RedFlag

# OCR confusions repaired only inside tokens that should be all digits.
_DIGIT_FIX = str.maketrans(
    {"O": "0", "o": "0", "D": "0", "I": "1", "l": "1", "|": "1", "S": "5", "B": "8"}
)
_D = "[0-9OoDIl|SB]"
_DATE_RE = re.compile(rf"(?<![\w/])({_D}{{1,2}})/({_D}{{1,2}})/({_D}{{4}})(?![\w/])")

DATE_FACTS = frozenset(
    {
        "member_dob",
        "coverage_start",
        "coverage_end",
        "order_date",
        "planned_service_date",
        "clinical_note_date",
        "therapy_start_date",
        "therapy_end_date",
        "prior_lumbar_mri_date",
    }
)
TEXT_FACTS = frozenset(
    {
        "member_id",
        "member_name",
        "plan_name",
        "ordering_provider_name",
        "cpt_code",
        "ordering_provider_npi",
    }
)

RED_FLAG_KEYWORDS: dict[RedFlag, tuple[str, ...]] = {
    RedFlag.CAUDA_EQUINA: ("urinary retention", "saddle anesthesia", "bowel incontinence"),
    RedFlag.NEURO_DEFICIT: ("foot drop", "progressive weakness", "dorsiflexion"),
    RedFlag.MALIGNANCY: ("cancer", "weight loss", "night pain"),
    RedFlag.INFECTION: ("fever", "iv drug"),
    RedFlag.FRACTURE: ("fall with", "steroid", "fracture"),
}
SYMPTOMS_PERSIST_PHRASES = (
    "symptoms persist",
    "unchanged",
    "little change in pain",
    "pain persists",
)
CARE_TYPES = (
    ("physical therapy", "physical_therapy"),
    ("chiropractic", "chiropractic"),
    ("home exercise", "home_exercise"),
)


def _squash(s: str) -> str:
    return " ".join(s.split())


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------


def find_dates(text: str) -> list[str]:
    out = []
    for m in _DATE_RE.finditer(text):
        mm, dd, yyyy = (g.translate(_DIGIT_FIX) for g in m.groups())
        try:
            d = date(int(yyyy), int(mm), int(dd))
        except ValueError:
            continue
        if 1900 <= d.year <= 2100:
            out.append(d.isoformat())
    return out


def parse_date(text: str) -> str | None:
    found = find_dates(text)
    return found[0] if found else None


def valid_member_id(s: str) -> bool:
    return bool(re.fullmatch(r"CRH\d{9}", s))


def _member_id(text: str) -> str | None:
    # OCR may read C as G and split the digits with a space ("GRHO1 5427321").
    m = re.search(rf"[CG]RH\s?((?:{_D}\s?){{8}}{_D})(?!\w)", text)
    if not m:
        return None
    mid = "CRH" + "".join(m.group(1).split()).translate(_DIGIT_FIX)
    return mid if valid_member_id(mid) else None


def parse_icd10(text: str) -> list[str]:
    codes = []
    for m in re.finditer(r"\b([A-Z])([0-9O]{2})\.([0-9O]{1,4})\b", text):
        code = f"{m.group(1)}{m.group(2).translate(_DIGIT_FIX)}.{m.group(3).translate(_DIGIT_FIX)}"
        if code not in codes:
            codes.append(code)
    return codes


def parse_cpt(text: str) -> str | None:
    m = re.search(rf"CPT\s*({_D}{{5}})(?!\w)", text)
    return m.group(1).translate(_DIGIT_FIX) if m else None


def parse_npi(text: str) -> str | None:
    for m in re.finditer(rf"(?<![\w])({_D}{{10}})(?![\w])", text):
        npi = m.group(1).translate(_DIGIT_FIX)
        if npi.isdigit() and npi_is_valid(npi):
            return npi
    return None


def label_value(line: str, label: str, threshold: float = 0.8) -> str | None:
    """The text after `label:` when the line's label fuzzy-matches `label`."""
    head, sep, rest = line.partition(":")
    if not sep:
        return None
    ratio = SequenceMatcher(None, _squash(head).lower(), label.lower()).ratio()
    return rest.strip() if ratio >= threshold else None


# ---------------------------------------------------------------------------
# normalize: raw text for one fact -> (ok, value)
# ---------------------------------------------------------------------------


def _has_word(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", text) for w in words)


def _red_flags(text: str) -> tuple[bool, Any]:
    low = text.lower()
    found = [rf.value for rf, kws in RED_FLAG_KEYWORDS.items() if any(k in low for k in kws)]
    if found:
        return True, found
    if _has_word(low, "none", "no"):
        return True, []
    return False, None


def _visit_count(text: str) -> tuple[bool, Any]:
    for pat in (r"(\d+)\s*visits?\b", r"attended:?\s*(\d+)", r"^\s*(\d+)\s*$"):
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            n = int(m.group(1))
            return (True, n) if 0 < n < 200 else (False, None)
    return False, None


def _name(text: str) -> tuple[bool, Any]:
    tokens = _squash(text).split()
    while tokens and len(re.sub(r"\W", "", tokens[-1])) <= 1:  # OCR junk: "Alexander . t"
        tokens.pop()
    s = " ".join(tokens).strip(" .;,")
    s = re.sub(r"\s*[.,]\s*(MD|DO|NP|PA-C|DPT)\b\.?$", r", \1", s)
    return (True, s) if len(re.findall(r"[A-Za-z]{2,}", s)) >= 2 else (False, None)


def normalize(name: str, raw: str) -> tuple[bool, Any]:
    text = _squash(raw)
    low = text.lower()
    if name == "prior_lumbar_mri_date" and "no prior" in low:
        return True, None
    if name in DATE_FACTS:
        d = parse_date(text)
        return (True, d) if d else (False, None)
    if name == "member_id":
        mid = _member_id(text)
        return (True, mid) if mid else (False, None)
    if name == "ordering_provider_npi":
        npi = parse_npi(text)
        return (True, npi) if npi else (False, None)
    if name == "cpt_code":
        cpt = parse_cpt(text) or (text if re.fullmatch(r"\d{5}", text) else None)
        return (True, cpt) if cpt else (False, None)
    if name == "icd10_codes":
        codes = parse_icd10(text)
        return (True, codes) if codes else (False, None)
    if name in {"member_name", "ordering_provider_name", "plan_name"}:
        return _name(text)
    if name == "plan_type":
        if not re.fullmatch(r"[A-Za-z ]+", text):
            return False, None
        return True, "_".join(low.split())
    if name == "order_signed":
        if "/s/" in low or _has_word(low, "signed"):
            return True, True
        if not text.strip(" _:") or "___" in text:
            return True, False
        return False, None
    if name == "therapy_visit_count":
        return _visit_count(text)
    if name == "conservative_care_type":
        for phrase, value in CARE_TYPES:
            if phrase in low:
                return True, value
        return False, None
    if name == "symptoms_persist":
        return (True, True) if any(p in low for p in SYMPTOMS_PERSIST_PHRASES) else (False, None)
    if name == "red_flags":
        return _red_flags(text)
    if name == "new_neuro_findings":
        if _has_word(low, "yes"):
            return True, True
        if _has_word(low, "none", "no"):
            return True, False
        return False, None
    if name == "surgery_planned":
        if "not planned" in low:
            return True, False
        if "planned" in low:
            return True, True
        return False, None
    return False, None


# ---------------------------------------------------------------------------
# value_on_line: is this value really written on this line?
# ---------------------------------------------------------------------------

FUZZY_OCR = 0.85


def _text_on_line(needle: str, line: str, ocr: bool) -> bool:
    n, h = _squash(needle).lower(), _squash(line).lower()
    if not n:
        return False
    if n in h:
        return True
    if not ocr:
        return False
    best = 0.0
    for size in {len(n) - 1, len(n), len(n) + 1}:
        for i in range(max(len(h) - size + 1, 1)):
            best = max(best, SequenceMatcher(None, n, h[i : i + size]).ratio())
    return best >= FUZZY_OCR


def value_on_line(name: str, value: Any, line: str, ocr: bool) -> bool:
    if name in DATE_FACTS:
        if value is None:
            return name == "prior_lumbar_mri_date" and "no prior" in line.lower()
        if value in find_dates(line):
            return True
        y, m, d = str(value).split("-")
        return _text_on_line(f"{m}/{d}/{y}", line, ocr)
    if name in TEXT_FACTS:
        return isinstance(value, str) and _text_on_line(value, line, ocr)
    if name == "icd10_codes":
        found = set(parse_icd10(line))
        return bool(value) and all(c in found or _text_on_line(c, line, ocr) for c in value)
    ok, got = normalize(name, line)
    if name == "red_flags" and ok:
        return sorted(got) == sorted(value or [])
    return ok and got == value
