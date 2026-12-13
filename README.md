# PriorAuth Intelligence (Capstone Project, Group 1)

A multi-agent system that prepares prior-authorization packets for a lumbar spine MRI
(CPT 72148) under a fictional payer policy, CRHP-RAD-014. It is administrative only: it
does not diagnose, decide medical necessity or submit anything to a payer. See
[docs/proposal.docx](docs/proposal.docx).

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"            # core + tests
pip install -e ".[dev,data]"       # add the extras for your area: data, ml, dl, agents
cp .env.example .env               # then fill in API keys
pytest
```

## Layout

| Path | Contents | Owner |
|---|---|---|
| `data/policy/CRHP-RAD-014.md` | The payer policy, clauses C1.1–C7.3 | #3 |
| `data/cases/` | Generated cases, one folder each, with `gold.json` | #2 |
| `src/priorauth/schemas.py` | Shared data contracts (facts, criteria, packet, `CaseState`, `GoldCase`) | #1 |
| `src/priorauth/generator/` | Synthetic case generator | #2 |
| `src/priorauth/intake/` | `intake_documents` tool: OCR, page classifier, extraction | #2 |
| `src/priorauth/policy/` | Policy loader and `search_policy` tool | #3 |
| `src/priorauth/rules/` | Deterministic rules for C1–C7 | #3 |
| `src/priorauth/risk/` | Return-risk model | #3 |
| `src/priorauth/agents/` | Coordinator, Readiness & Risk, Packet & QA (LangGraph) | #4 |
| `src/priorauth/api/`, `ui/` | FastAPI service, Streamlit review screen | #4 |
| `src/priorauth/evaluation/` | Metrics, baselines, ablations | #1 |

Changes to `schemas.py` or the policy's clause IDs affect every area, so agree on them
as a team first.

## Evaluation cases

`data/cases/` holds 40 cases: `case_001` is hand-written; `case_002`..`case_040` are
generated label first by `priorauth.generator` (15 complete, 10 red-flag, 10 missing
documents, 5 conflicting therapy dates; 5 contain prompt injections; 15 dev, 25 test).
Each case folder has:

- `gold.json`: the true facts, criterion statuses and route (never shown to the agents)
- `documents/`: what the clinic sends; the only folder the intake tool reads
- `sources.json`: where each fact was written (file, page, line)
- `clean/`: clean copies of the ~40% of files that are scanned or faxed (image-only
  PDFs in `documents/`), for checking OCR; never read by intake

Rebuild with `python -m priorauth.generator.build --force` (seed 2026 by default).
The same seed always gives the same labels and dates; names, addresses and scan noise
are identical only with the library versions recorded in `data/cases/BUILD_INFO.json`,
so don't rebuild casually: it rewrites every case. `tests/test_cases.py` runs the rules
engine over every case and fails on any disagreement with gold.

**Scoring intake against gold:** don't compare extracted facts with `gold.json`'s
`facts` directly. Gold keeps each fact's true value even when the document stating it
is missing, and in conflicting-dates cases the clinical note gives its own therapy
dates (`details.note_overrides`). Use `priorauth.evaluation.gold.expected_facts(case_dir)`:
one entry per place a fact is written in `documents/`, with the value as written there. Patient details come from Faker rather
than Synthea: the scenarios need prior-authorization situations Synthea does not model.

## Data and licenses

All data is synthetic or public. Cedar Ridge Health Plan and CRHP-RAD-014 are fictional.
