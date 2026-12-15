"""Short IDs for facts, shared by every LLM part that cites evidence.

A language model never sees document text, only validated facts, each with an ID (F1, F2, ...
in state order) and its source. It cites those IDs and policy clause IDs (e.g. C4.2); code
maps the IDs back to the facts' SourceRefs and drops any ID that does not exist.
"""

from __future__ import annotations

from priorauth.schemas import Fact


def number_facts(facts: list[Fact]) -> dict[str, Fact]:
    """{"F1": first fact, "F2": second, ...} in the order given."""
    return {f"F{i}": fact for i, fact in enumerate(facts, 1)}


def fact_lines(numbered: dict[str, Fact]) -> str:
    """One line per fact for a prompt: 'F3 member_id = CRH015427321 (insurance_card.png, p.1,
    line 4)'. Values only, never the source quote, so no document text reaches the model."""
    return "\n".join(f"{fid} {f.name} = {f.value} ({f.source.label()})"
                     for fid, f in numbered.items())


def resolve(ids: list[str], numbered: dict[str, Fact]) -> tuple[list[Fact], list[str]]:
    """(facts for the IDs that exist, IDs that do not), preserving order, without duplicates."""
    found, unknown, seen = [], [], set()
    for fid in ids:
        key = fid.strip().upper()
        if key in seen:
            continue
        seen.add(key)
        if key in numbered:
            found.append(numbered[key])
        else:
            unknown.append(fid)
    return found, unknown
