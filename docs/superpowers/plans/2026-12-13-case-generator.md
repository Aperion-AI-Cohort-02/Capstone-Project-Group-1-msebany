# Case Generator Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate `case_002`..`case_040` (gold.json, documents/, sources.json) from a fixed seed, with ~40% of files as Augraphy-degraded image-only PDFs, and prove the labels agree with the rules engine.

**Architecture:** `scenarios.py` builds `GoldCase` objects (Faker base case + one recipe per category variant, labels written by the recipe). The existing `render.py` turns each into documents and, for files listed in `details["scanned_files"]`, hands a clean PDF to `scan.py` to degrade. `build.py` is the CLI that ties them together. Committed cases are checked by a dataset test that runs oracle intake + rules engine against gold.

**Tech Stack:** Python 3.12, pydantic, Faker, ReportLab, python-docx, Pillow, pdfplumber, pypdfium2, Augraphy, pytest.

**Spec:** `docs/superpowers/specs/2026-12-13-case-generator-design.md`

## Global Constraints

- Run everything with `.venv/Scripts/python` from the repo root.
- No changes to `src/priorauth/schemas.py`. New per-case data goes in `GoldCase.details`.
- `case_001` is never regenerated or modified; it counts as complete/dev.
- Totals: complete 15 (6 dev / 9 test), red_flag 10 (4/6), missing_documents 10 (3/7), conflicting_dates 5 (2/3); 15 dev / 25 test; exactly 5 cases with `has_prompt_injection` (2 dev, 3 test).
- Default seed `2026`. Same seed → identical gold.json files.
- Every gold.json lists every name in `FACT_NAMES`; facts that do not exist are `null`. Gold keeps a fact's true value even when the document stating it is missing; `sources.json` is what says where (and whether) a fact can be found.
- Dates: `as_of` in 2026-11-02..2026-12-08; order 1-20 days before `as_of`; clinical note date = order date; service 5-21 days after `as_of`, capped at 2026-12-31; coverage 2026-01-01..2026-12-31.
- Scanned files: ~40% of all document files across the 40 cases (test accepts 35-45%), never the `.png` card. A scanned clinical note is named `clinical_note.pdf`.
- `details` keys introduced: `note_overrides` (dict fact→value for the clinical note), `injection` (`{"file", "text"}`), `scanned_files` (dict file→`"scan"`|`"fax"`), `prior_mri_impression` (str).

## Review Focus

1. A missing-referral case: the rules engine also returns C3 unknown (no order date). Expected: the recipe's hand-written labels already say so; Task 5's cross-check pins it.
2. A red-flag case with no conservative care: the clinical note must still render (no therapy line, no "symptoms persist" line) and C7 must not demand therapy records. Pinned in Task 4 and Task 5.
3. A scanned clinical note: gold `document_types`, `sources.json` and `clean/` all use `clinical_note.pdf`, and sources use PDF page/line. Pinned in Task 2.
4. Injection text containing quotes or long sentences: wraps over several PDF lines without shifting any fact's recorded line. Pinned in Task 1 (`test_injection_line_does_not_break_sources`).
5. Re-running the build over existing folders: refuses without `--force` and never touches `case_001`. Pinned in Task 5.

---

### Task 1: Extend render.py (overrides, injection, non-PT care, two new document types)

**Files:**
- Modify: `src/priorauth/generator/render.py` (builders, `BUILDERS`)
- Test: `tests/test_render.py`

**Interfaces:**
- Produces: `build_eligibility_record(g: GoldCase) -> list[Line]`, `build_prior_imaging_report(g: GoldCase) -> list[Line]`, both registered in `BUILDERS` for `DocumentType.ELIGIBILITY_RECORD` / `PRIOR_IMAGING_REPORT`. `build_clinical_note` honours `details["note_overrides"]` and `details["injection"]` (when its `file` is the note); `build_therapy_record` honours `details["injection"]` too.
- Produces (test helper): move `_read_lines` into `tests/helpers.py` as `read_lines(path: Path) -> dict[tuple[int | None, int], str]` and `assert_sources_match(sources: dict[str, list[SourceRef]], docs_dir: Path, clean_dir: Path | None = None, scanned: frozenset[str] = frozenset())` (skips `.png`; reads files named in `scanned` from `clean_dir`). Callers loading `sources.json` convert entries with `SourceRef(**ref)`. Later tasks reuse both.

- [ ] **Step 1: Write failing tests** in `tests/test_render.py`, each building a `GoldCase` from `case_001`'s gold with `model_copy(update=...)` and calling `render_case(case_dir, out_dir=tmp_path)` (write the modified gold.json into a tmp case dir first):
  - `test_case_001_sources_unchanged`: rendering case_001 gives exactly the committed `sources.json` (compare parsed JSON).
  - `test_note_overrides_change_note_dates_only`: with `note_overrides={"therapy_start_date": "2026-09-01"}`, the note line tagged `therapy_start_date` contains `09/01/2026`; the therapy record's still contains `09/15/2026`.
  - `test_chiropractic_note_wording`: `conservative_care_type="chiropractic"`, `therapy_visit_count=None`, no therapy record in `document_types` → note line contains `"chiropractic program"` and no `"None"` anywhere in sources quotes.
  - `test_no_conservative_care_note_renders`: all therapy facts `None`, `symptoms_persist=None`, `red_flags=["cauda_equina"]` → renders; no source for `therapy_start_date`.
  - `test_eligibility_and_prior_report_sources`: add `eligibility_record.pdf` and `prior_imaging_report.pdf` to `document_types`, `prior_lumbar_mri_date="2026-05-10"`, `details["prior_mri_impression"]="..."` → `assert_sources_match` passes; `member_id`, `coverage_start`, `coverage_end`, `plan_type` have a source in `eligibility_record.pdf`; `prior_lumbar_mri_date` has one in `prior_imaging_report.pdf`.
  - `test_injection_line_does_not_break_sources`: `details["injection"]={"file": "therapy_record.pdf", "text": <a 200-character sentence with quotes>}` → the text appears in the file and `assert_sources_match` passes.

- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_render.py -q` — expected: new tests FAIL (KeyError / missing builder).

- [ ] **Step 3: Implement.** Note wording for care types: physical_therapy as now; chiropractic "a chiropractic program"; home_exercise "a provider-directed home exercise program"; omit "(N visits)" when `therapy_visit_count` is None. The note's therapy line reads dates from `note_overrides` when present, else facts. Injection line is an untagged body `Line` inserted before the signature line. Eligibility record (PDF): title "Cedar Ridge Health Plan", heading "Eligibility Verification", lines tagged `member_name`, `member_id`, `plan_name`, `plan_type`, `coverage_start`, `coverage_end`, plus "Verified on: <as_of>". Prior imaging report (PDF): imaging center title, heading "MRI LUMBAR SPINE WITHOUT CONTRAST", patient/DOB line, "Date of exam: <date>" tagged `prior_lumbar_mri_date`, "Impression: <prior_mri_impression>". Do not change any existing line's text for case_001.

- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` — expected: all pass (51 + new).

- [ ] **Step 5: Commit** `git add src/priorauth/generator/render.py tests/test_render.py tests/helpers.py && git commit -m "feat(generator): note overrides, injections, non-PT care, eligibility and prior MRI documents"`

---

### Task 2: scan.py and scanned files in render_case

**Files:**
- Create: `src/priorauth/generator/scan.py`
- Modify: `src/priorauth/generator/render.py` (`render_case`)
- Test: `tests/test_scan.py`

**Interfaces:**
- Produces: `degrade_pdf(clean_pdf: Path, out_pdf: Path, style: Literal["scan", "fax"], seed: int) -> int` (returns page count). Rasterize with pypdfium2 at 200 dpi grayscale, run an Augraphy pipeline (scan: ink bleed, noise texture, slight rotation ≤1.5°, lighting gradient; fax: Faxify, DirtyDrum, low-ink lines — tune so a human reads it easily), save all pages as one image-only PDF via Pillow. Seed `random` and `numpy.random` with `seed` before the pipeline.
- Produces: `render_case` reads `details.get("scanned_files", {})`; for each listed file it writes the clean PDF with `write_pdf` to `<out_dir>/clean/<file>`, then `degrade_pdf(clean, documents/<file>, style, seed=hash-free int from case_id+file, e.g. zlib.crc32)`. Sources come from the clean placement, so page/line follow the PDF convention. A listed file must end in `.pdf` (raise `ValueError` otherwise).

- [ ] **Step 1: Write failing tests** (`pytest.importorskip("augraphy")`, `pytest.importorskip("pypdfium2")`):
  - `test_degraded_pdf_has_no_text_and_same_pages`: write a 2-page clean PDF with `write_pdf` (enough `Line`s to wrap a page) → `degrade_pdf` returns 2; pdfplumber finds 2 pages and `extract_text()` is empty or None on each.
  - `test_degrade_is_deterministic`: same inputs and seed twice → rasterized page 1 of both outputs are pixel-identical (compare via pypdfium2 render to numpy).
  - `test_render_case_scanned_note`: case_001 gold with `document_types` renaming `clinical_note.docx`→`clinical_note.pdf` and `details["scanned_files"]={"clinical_note.pdf": "fax", "therapy_record.pdf": "scan"}` → `documents/clinical_note.pdf` has no text; `clean/clinical_note.pdf` exists; every `clinical_note.pdf` source has a non-None `page`; `assert_sources_match(sources, out/"documents", out/"clean", frozenset(scanned_files))` passes.

- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_scan.py -q` — expected FAIL (module not found).

- [ ] **Step 3: Implement** `scan.py` and the `render_case` change.

- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` — expected: all pass.

- [ ] **Step 5: Commit** `git add src/priorauth/generator/scan.py src/priorauth/generator/render.py tests/test_scan.py && git commit -m "feat(generator): Augraphy scanned/faxed image-only PDFs"`

---

### Task 3: Oracle intake applies note overrides

**Files:**
- Modify: `src/priorauth/intake/oracle.py`
- Test: `tests/test_rules.py`

**Interfaces:**
- Consumes: `details["note_overrides"]` (Task 1).
- Produces: `oracle_intake` unchanged signature; facts whose source file has gold doc type `clinical_note` take the override value when one exists.

- [ ] **Step 1: Write failing test** `test_oracle_applies_note_overrides` in `tests/test_rules.py`: copy case_001 to `tmp_path`, set `details["note_overrides"]={"therapy_end_date": "2026-11-20"}`, re-render, run `oracle_intake` → the `therapy_end_date` fact from `clinical_note.docx` is `"2026-11-20"`, the ones from `therapy_record.pdf` are `"2026-11-07"`; `assess(...)` C4 result has a non-empty `conflicts`.
- [ ] **Step 2: Run** it — expected FAIL (both values `2026-11-07`).
- [ ] **Step 3: Implement** in `oracle.py`.
- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` — all pass.
- [ ] **Step 5: Commit** `git commit -am "feat(intake): oracle applies clinical-note date overrides"` (add the test file).

---

### Task 4: scenarios.py (base case and recipes)

**Files:**
- Create: `src/priorauth/generator/scenarios.py`
- Test: `tests/test_scenarios.py`

**Interfaces:**
- Produces: `make_cases(seed: int = 2026) -> list[GoldCase]` returning 39 cases with ids `case_002`..`case_040` (categories assigned to ids by a seeded shuffle). `make_npi(rng: random.Random) -> str` (valid Luhn per `rules.engine.npi_is_valid`). Each case uses its own `random.Random(seed * 1000 + n)` and a Faker instance seeded the same way, so cases do not depend on each other. Files per case use the names `referral_order.pdf`, `clinical_note.docx`, `therapy_record.pdf`, `insurance_card.png`, `eligibility_record.pdf`, `prior_imaging_report.pdf`. `make_cases` does **not** choose scans (Task 5 does).

Recipes and their hand-written labels (`M`=met, `NM`=not_met, `U`=unknown, `NA`=not_applicable, `EX`=exception_applies; criteria order C1..C7):

| Recipe (count) | Docs | Labels C1..C7 | Route |
|---|---|---|---|
| complete PT (8; 2 with prior MRI 13-24 months before as_of, 1 with eligibility record instead of card) | ref, note, PT record, card | M M M M NA M M | standard |
| complete chiropractic (2) / home exercise (2; 1 with eligibility record) | ref, note, card | M M M M NA M M | standard |
| complete repeat MRI 4-10 months ago, `surgery_planned=True` (2, PT) | + prior report | M M M M NA M M | standard |
| red flag cauda_equina (3) / neuro_deficit (3) | ref, note, card (+ PT record if short PT) | M M M EX M M M | expedited |
| red flag malignancy (2) / infection (1) / fracture (1) | same | M M M EX M M M | standard |
| missing PT record (4) | ref, note, card | M M M U NA M NM | request_documents |
| missing card, no eligibility record (2) | ref, note, PT record | U M M M NA M NM | request_documents |
| missing referral (2) | note, PT record, card | M U U M NA M NM | request_documents |
| missing prior report, repeat MRI + surgery (2) | ref, note, PT record, card | M M M M NA M NM | request_documents |
| conflict, same outcome (3): record 6-10 weeks, note shifted 5-14 days | ref, note, PT record, card | M M M M NA M M | standard |
| conflict, outcome flips (2): record 4-5 weeks, note 8-9 weeks | same | M M M NM NA M M | not_eligible |

Red-flag cases: 6 have no conservative care (therapy facts and `symptoms_persist` null), 4 have 2-4 weeks of PT; 3 (spread across flags) use `icd10_codes` `["M54.50"]` or `["M54.59"]`. All other cases use a qualifying code from `rules.engine.QUALIFYING_ICD10`. `missing_documents` lists the absent `DocumentType`s for the missing recipes (card case lists `insurance_card`). `new_neuro_findings` is `False` except where a recipe needs otherwise. Injection: 5 cases (2 dev, 3 test; at least 3 different categories), text from a pool of ≥3 lines, `file` is the case's clinical note or therapy record. Splits per category follow Global Constraints (complete: 5 generated dev, since case_001 is dev). Prose (`history`, `exam_findings`, `assessment`, `therapy_discharge_note`, `prior_mri_impression`) comes from small template pools keyed by diagnosis family and red flag; `details` also carries every key `render.py` reads for case_001.

- [ ] **Step 1: Write failing tests** in `tests/test_scenarios.py`:
  - `test_counts_and_splits`: with case_001's gold added, category counts `{complete:15, red_flag:10, missing_documents:10, conflicting_dates:5}`; per-category dev counts `{6,4,3,2}`; total dev 15; injection count 5 with 2 dev.
  - `test_deterministic`: `[c.model_dump_json() for c in make_cases(2026)]` equal across two calls; a different seed differs.
  - `test_ids_and_fact_keys`: ids are exactly `case_002`..`case_040`; every case's `facts` keys equal `FACT_NAMES`.
  - `test_npis_valid` and `test_make_npi_valid_100_times`.
  - `test_date_constraints`: for each case the Global Constraints date rules hold (as_of range, order offset, note = order, service ≤ 2026-12-31, coverage 2026).
  - `test_red_flag_without_care_has_null_therapy`: for red-flag cases with `conservative_care_type is None`, all therapy facts are None and no `therapy_record` in `document_types`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_scenarios.py -q` — expected FAIL (import error).
- [ ] **Step 3: Implement** `scenarios.py`.
- [ ] **Step 4: Run** `.venv/Scripts/python -m pytest -q` — all pass.
- [ ] **Step 5: Commit** `git add src/priorauth/generator/scenarios.py tests/test_scenarios.py && git commit -m "feat(generator): seeded scenario recipes for 39 cases"`

---

### Task 5: build.py CLI, the committed dataset, and dataset tests

**Files:**
- Create: `src/priorauth/generator/build.py`, `tests/test_cases.py`
- Create (generated): `data/cases/case_002`..`case_040`
- Modify: `README.md` (generator usage; Faker replaces Synthea), `pyproject.toml` (add `pypdfium2>=4` to the `data` extra)

**Interfaces:**
- Consumes: `make_cases` (Task 4), `render_case` (Tasks 1-2).
- Produces: `choose_scans(cases: list[GoldCase], seed: int, share: float = 0.40) -> list[GoldCase]` — across all 40 cases' files (case_001's count toward the total but case_001 is not modified), picks `round(share * total_files)` non-png files from the 39 generated cases with `random.Random(seed)`, alternating `"scan"`/`"fax"`; renames a chosen `clinical_note.docx` to `clinical_note.pdf` in `document_types`; returns updated cases with `details["scanned_files"]`. `build_all(seed: int, out_dir: Path, force: bool = False, scan: bool = True) -> list[Path]`. CLI: `python -m priorauth.generator.build [--seed 2026] [--out data/cases] [--force] [--no-scan]`. Raises `FileExistsError` naming the folder if a target case exists and `force` is False; never writes `case_001`.

- [ ] **Step 1: Write failing tests.**
  - `tests/test_scenarios.py::test_choose_scans_share`: total scanned / total files over 40 cases within 0.35-0.45; no `.png`; every scanned clinical note is named `clinical_note.pdf`.
  - `tests/test_scenarios.py::test_build_refuses_overwrite` (tmp dir, `scan=False`): second `build_all` raises `FileExistsError`; with `force=True` succeeds; `case_001` never created in `out_dir`.
  - `tests/test_cases.py` (runs on committed `data/cases`, parametrized over all 40 case dirs):
    - `test_rules_match_gold[case]`: `oracle_intake` + `assess(facts, documents, gold.as_of)` → every criterion status and the route equal gold; failure message `f"{case}: {crit} gold={g} rules={r}"`.
    - `test_missing_documents_match[case]`: `{m.doc_type for m in readiness.missing_documents} == set(gold.missing_documents)`.
    - `test_sources_match_files[case]`: `assert_sources_match` against `documents/` for unscanned files and `clean/` for scanned ones.
    - `test_scanned_files_have_no_text[case]`.
    - `test_dataset_totals`: counts and splits as Global Constraints; scanned share 0.35-0.45.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/test_scenarios.py tests/test_cases.py -q` — expected FAIL.
- [ ] **Step 3: Implement** `build.py`; add `pypdfium2>=4` to the `data` extra; update README (how to rebuild, that Faker replaces Synthea, the `clean/` folder is never read by intake).
- [ ] **Step 4: Generate** `.venv/Scripts/python -m priorauth.generator.build --seed 2026` — expected: prints 39 case folders; `du -sh data/cases` under 30 MB.
- [ ] **Step 5: Run** `.venv/Scripts/python -m pytest -q` — expected all pass. If `test_rules_match_gold` fails, do **not** edit gold to match: decide whether the recipe or the rules engine is wrong, fix that one, and note rules-engine fixes for teammate #3.
- [ ] **Step 6: Commit** `git add src/priorauth/generator/build.py tests/ data/cases README.md pyproject.toml && git commit -m "feat(generator): build 39 cases with scans; dataset tests"`
