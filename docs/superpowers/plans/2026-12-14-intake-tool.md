# Intake Tool Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the answer-key stand-in (`intake/oracle.py`) with a real `intake_documents` tool that reads only `documents/`, classifies each file by its text, and extracts cited facts by rules, with an optional Claude layer for the gaps; plus a scoring script.

**Architecture:** `text.py` turns each file into numbered lines (pdfplumber, python-docx, or OpenCV + Tesseract with a file-hash cache). `classify.py` (TF-IDF + logistic regression) types each document. `normalize.py` holds value parsing and validation shared by `rules.py` (labelled-line regexes and keyword lists, the baseline) and `llm.py` (Claude structured extraction for missing facts, every value checked against its cited line). `tool.py` ties them together behind the existing `IntakeFn` signature; `evaluation/intake_eval.py` scores against `expected_facts()`.

**Tech Stack:** Python 3.12, pydantic, pdfplumber, python-docx, pypdfium2, OpenCV, pytesseract (Tesseract 5), scikit-learn, joblib, anthropic (optional), pytest.

**Spec:** `docs/superpowers/specs/2026-12-14-intake-tool-design.md`

## Global Constraints

- Run everything with `.venv/Scripts/python` from the repo root; branch `intake-tool`.
- No changes to `src/priorauth/schemas.py`.
- Intake opens only regular files directly inside the `documents_dir` it is given. It never reads `gold.json`, `sources.json`, `clean/`, `BUILD_INFO.json`, and never uses a file name to decide a type or a value.
- Line numbering (from `render.py`): PDF = (page, line within page as `page.extract_text().splitlines()` gives it, from 1); DOCX = (None, index of non-empty paragraph, from 1); image = (1, OCR line from the top, from 1).
- Value formats as in `gold.json`: dates ISO `YYYY-MM-DD`; `icd10_codes`, `red_flags` lists of str; `therapy_visit_count` int; booleans for `order_signed`, `symptoms_persist`, `new_neuro_findings`, `surgery_planned`; `plan_type` in {`commercial`, `medicare_advantage`}; `conservative_care_type` in {`physical_therapy`, `chiropractic`, `home_exercise`}; "no prior MRI" → `prior_lumbar_mri_date=None`; "Red flags: none identified." → `red_flags=[]`.
- A value that fails validation is not emitted.
- Confidence: 1.0 text-layer/DOCX rules facts, 0.9 OCR rules facts, 0.8 Claude facts.
- Classifier: unknown → `DocumentType.OTHER` when top probability < 0.5. Trained on generator seeds 1, 2 (train) and 3 (held out); never 2026.
- Claude: default model `claude-opus-5-5`, env override `PRIORAUTH_INTAKE_MODEL`, `output_config={"effort": "low"}`, one request per document with gaps, refusal fallbacks `fallbacks="default"` (beta `server-side-fallback-2026-07-01`). Fuzzy ratio ≥ 0.85 for value-on-line checks on OCR lines; exact substring on text lines.
- Fuzzy label match: `difflib.SequenceMatcher` ratio ≥ 0.8.
- Scoring: citation exact on clean files, ±2 lines on scanned PDFs, any line on PNG cards.
- Tesseract lookup order: `TESSERACT_CMD` env var, then `tesseract` on PATH, then `C:\Program Files\Tesseract-OCR\tesseract.exe` (where winget/UB Mannheim installs it; not added to PATH). OCR tests skip when none is found.
- OCR cache: `.cache/ocr/<sha256>.json` (gitignored).

## Review Focus

1. Tesseract missing or broken: intake still returns every document (image ones typed `other`, no facts) and logs a warning; it never raises. Pinned in Task 7 (`test_intake_without_tesseract`).
2. Stray files in `documents/` (`desktop.ini`, `Thumbs.db`, `.txt` on a OneDrive folder): listed as `other` with no text and no facts, never a crash. Pinned in Task 7 (`test_unsupported_file_is_other`).
3. OCR-garbled dates (`1O/25/2O26`, `10/25/2O26`) parse; impossible ones (`13/45/2026`) are rejected rather than emitted. Pinned in Task 3.
4. A multi-page PDF: line numbers restart at 1 on page 2 and match `render.write_pdf`'s placement. Pinned in Task 1 (`test_multipage_pdf_line_numbers`).
5. The non-red-flag exam line "No saddle anesthesia; no bladder or bowel changes reported." yields no red flag; only the `Red flags:` line counts. Pinned in Task 4 (`test_exam_negation_is_not_a_red_flag`).

---

### Task 1: Read text-layer PDFs and DOCX into numbered lines

**Files:**
- Create: `src/priorauth/intake/text.py`
- Modify: `pyproject.toml` (`data` extra: add `"scikit-learn>=1.4"`, `"joblib>=1.3"`), `.gitignore` (add `.cache/`)
- Test: `tests/test_intake_text.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Line: page: int | None; number: int; text: str; ocr: bool = False`
  - `@dataclass class DocText: file: str; lines: list[Line]; is_scan: bool; is_image: bool; page_count: int` with property `text -> str` (lines joined by `\n`)
  - `read_document(path: Path, cache_dir: Path | None = DEFAULT_CACHE) -> DocText` where `DEFAULT_CACHE = Path(".cache/ocr")`
  - `SUPPORTED = {".pdf", ".docx", ".png", ".jpg", ".jpeg"}`; other suffixes return `DocText(file, [], False, False, 1)`.

- [ ] **Step 1: Write the failing tests**

```python
CASES = Path(__file__).resolve().parents[1] / "data" / "cases"

@pytest.mark.parametrize("case_dir", sorted(CASES.glob("case_*")), ids=lambda p: p.name)
def test_text_lines_match_sources(case_dir):
    # every source on a non-scanned, non-PNG file: the line read has the quote's text
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
    scanned = set(gold.details.get("scanned_files", {}))
    sources = json.loads((case_dir / "sources.json").read_text("utf-8"))
    docs = {}
    for refs in sources.values():
        for r in refs:
            if r["file"] in scanned or r["file"].endswith(".png"):
                continue
            doc = docs.setdefault(r["file"], read_document(case_dir / "documents" / r["file"]))
            line = next(l for l in doc.lines if (l.page, l.number) == (r.get("page"), r["line"]))
            assert " ".join(line.text.split()) == " ".join(r["quote"].split())

def test_multipage_pdf_line_numbers(tmp_path):
    # from priorauth.generator.render import Line as Line_, write_pdf
    lines = [Line_(f"Row {i}") for i in range(1, 81)]
    placed = write_pdf(lines, tmp_path / "long.pdf")
    doc = read_document(tmp_path / "long.pdf")
    assert doc.page_count == max(p.page for p in placed) >= 2
    assert [(l.page, l.number, l.text) for l in doc.lines] == [(p.page, p.line, p.text) for p in placed]

def test_docx_has_no_page_and_skips_empty_paragraphs(): ...  # case_001 clinical_note.docx: all pages None, numbers 1..n contiguous, no empty text
def test_text_pdf_is_not_scan(): ...  # case_001 referral_order.pdf: is_scan False, is_image False
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python -m pytest tests/test_intake_text.py -q`
Expected: FAIL (`ModuleNotFoundError: priorauth.intake.text`)

- [ ] **Step 3: Implement `read_document` for PDF text layers and DOCX in `src/priorauth/intake/text.py`**

PDF: open with pdfplumber; per page, `extract_text() or ""`; if it has ≥ 20 non-space characters, number `splitlines()` from 1 without filtering anything (the same as `tests/helpers.read_lines`). Pages below 20 characters go to `_ocr_page` (Task 2; for now return no lines for them). DOCX: non-empty paragraphs, `page=None`. Apply the `pyproject.toml` and `.gitignore` edits.

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python -m pytest tests/test_intake_text.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/text.py tests/test_intake_text.py pyproject.toml .gitignore
git commit -m "feat(intake): read text-layer PDFs and DOCX into numbered lines"
```

---

### Task 2: OCR for scanned PDFs and PNG cards (OpenCV + Tesseract, cached)

Prerequisite (owner, manual): install Tesseract 5 (Windows: UB Mannheim build), then `pip install -e ".[dev,data]"`. Set `TESSERACT_CMD` if it is not on PATH.

**Files:**
- Modify: `src/priorauth/intake/text.py`
- Test: `tests/test_intake_ocr.py`

**Interfaces:**
- Consumes: `Line`, `DocText`, `read_document` (Task 1)
- Produces: `tesseract_available() -> bool`; `preprocess(img: np.ndarray) -> np.ndarray`; `ocr_image(img: PIL.Image.Image) -> list[str]`; `read_document` now fills lines for image pages with `ocr=True`, sets `is_scan=True` for PDFs with any OCR'd page and `is_image=True` for PNG/JPG (`is_scan` False for those).

- [ ] **Step 1: Write the failing tests** (module-level skip: `if not tesseract_available(): pytest.skip(...)`)

```python
def test_card_ocr_lines_close_to_sources():
    # case_001..case_010 insurance_card.png: for each source on the card, the OCR line with the
    # same number has SequenceMatcher ratio >= 0.8 to the quote, for >= 90% of sources
def test_scanned_pdf_ocr_close_to_clean():
    # every scanned file in dev cases: OCR lines vs the clean PDF's lines; median ratio >= 0.85,
    # and for >= 80% of sources the OCR line within ±2 of the source line has ratio >= 0.8
def test_ocr_cache_reused(tmp_path, monkeypatch):
    # second read_document of the same file does not call pytesseract (monkeypatch it to raise)
def test_scan_flags():
    # a scanned PDF: is_scan True, all lines ocr=True; a PNG card: is_image True, is_scan False
```

- [ ] **Step 2: Run to verify failure**

Run: `.venv/Scripts/python -m pytest tests/test_intake_ocr.py -q`
Expected: FAIL (no OCR lines yet), or SKIP if Tesseract is not installed (install it first).

- [ ] **Step 3: Implement OCR in `text.py`**

Render image-only PDF pages with `pypdfium2` at scale `300/72`. `preprocess`: grayscale → `cv2.medianBlur(…, 3)` → deskew (angle from `cv2.minAreaRect` of dark pixels, rotate only if |angle| > 0.3°) → Otsu threshold. `ocr_image`: `pytesseract.image_to_data(..., config="--psm 6", output_type=DICT)`, group words by `(block_num, par_num, line_num)`, order groups by their top coordinate, join words with spaces, drop empty lines. Cache `{"pages": [[line, …], …]}` under `cache_dir/<sha256 of file bytes>.json`. Set `pytesseract.pytesseract.tesseract_cmd` from `TESSERACT_CMD` when set. If Tesseract fails, log a warning and return no lines for that page.

- [ ] **Step 4: Run to verify pass**

Run: `.venv/Scripts/python -m pytest tests/test_intake_ocr.py tests/test_intake_text.py -q`
Expected: PASS. If the scanned-PDF thresholds miss, tune `preprocess` (not the thresholds) and note what changed in the commit message.

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/text.py tests/test_intake_ocr.py
git commit -m "feat(intake): OCR image pages and cards with OpenCV clean-up and a cache"
```

---

### Task 3: Value normalisation and validation

**Files:**
- Create: `src/priorauth/intake/normalize.py`
- Test: `tests/test_intake_normalize.py`

**Interfaces:**
- Produces:
  - `parse_date(text: str) -> str | None`: first `MM/DD/YYYY` in text after OCR repairs inside date-like tokens (`O/o→0`, `l/I/|→1`, `S→5`, `B→8`); ISO string; None if invalid or year outside 1900–2100.
  - `find_dates(text: str) -> list[str]`: all valid dates in order, ISO.
  - `valid_member_id(s) -> bool` (`^CRH\d{9}$`), `parse_icd10(text) -> list[str]` (`[A-Z]\d{2}\.\d{1,4}`, OCR `O→0` inside digits), `parse_cpt(text) -> str | None` (5 digits after "CPT"), `parse_npi(text) -> str | None` (10 digits passing `rules.engine.npi_is_valid`).
  - `label_value(line: str, label: str, threshold: float = 0.8) -> str | None`: if the text before the first `:` fuzzy-matches `label` (case-insensitive), return the stripped remainder; else None. When a line holds two labelled fields (`Insurance: X   Member ID: Y`), callers split on runs of ≥ 2 spaces first.
  - `normalize(name: str, raw: str) -> tuple[bool, Any]`: `(ok, value)` turning the raw text written for fact `name` into its gold format (dates, ints, booleans, enums, lists) and validating it; used by `rules.py` and `llm.py`.
  - `value_on_line(name: str, value: Any, line: str, ocr: bool) -> bool`: the value's written form (`MM/DD/YYYY` for dates, digits for ids, the code for ICD-10, keyword evidence for enums/booleans/red flags) appears in `line`: substring on text lines, fuzzy (ratio ≥ 0.85 over a sliding window) on OCR lines.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("raw,iso", [("Date of visit: 10/25/2026", "2026-10-25"),
    ("1O/25/2O26", "2026-10-25"), ("10/25/2O26", "2026-10-25"), ("13/45/2026", None),
    ("no date here", None)])
def test_parse_date(raw, iso): assert parse_date(raw) == iso
def test_parse_npi_rejects_bad_check_digit(): assert parse_npi("NPI: 2122838016") == "2122838016"; assert parse_npi("NPI: 2122838017") is None
def test_label_value_fuzzy(): assert label_value("Date of vlsit: 10/25/2026", "Date of visit") == "10/25/2026"; assert label_value("Plan of care: x", "Date of visit") is None
def test_parse_icd10(): assert parse_icd10("Assessment: M51.16 Intervertebral ...; M48.O62 Spinal") == ["M51.16", "M48.062"]
def test_normalize_plan_type(): assert normalize("plan_type", "Medicare Advantage") == (True, "medicare_advantage")
def test_value_on_line_rejects_invented(): assert not value_on_line("order_date", "2026-10-26", "Date of order: 10/25/2026", ocr=False)
def test_value_on_line_fuzzy_on_ocr(): assert value_on_line("member_id", "CRH015427321", "Member lD: CRH0154273Z1", ocr=True)
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_normalize.py -q` → FAIL (module missing)

- [ ] **Step 3: Implement `normalize.py`** with the signatures above.

- [ ] **Step 4: Run to verify pass** — same command → PASS

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/normalize.py tests/test_intake_normalize.py
git commit -m "feat(intake): value parsing and validation shared by rules and Claude"
```

---

### Task 4: Rule extraction (the baseline)

**Files:**
- Create: `src/priorauth/intake/rules.py`
- Test: `tests/test_intake_rules.py`

**Interfaces:**
- Consumes: `DocText`, `Line` (Task 1); everything in `normalize.py` (Task 3)
- Produces:
  - `FACTS_BY_TYPE: dict[DocumentType, frozenset[str]]`, taken from the builders in `generator/render.py`:
    - REFERRAL_ORDER: order_date, member_name, member_dob, plan_name, member_id, cpt_code, icd10_codes, planned_service_date, ordering_provider_name, ordering_provider_npi, order_signed
    - CLINICAL_NOTE: member_name, member_dob, clinical_note_date, conservative_care_type, therapy_start_date, therapy_end_date, therapy_visit_count, symptoms_persist, prior_lumbar_mri_date, red_flags, new_neuro_findings, icd10_codes, cpt_code, surgery_planned
    - THERAPY_RECORD: conservative_care_type, therapy_start_date, therapy_end_date, therapy_visit_count, symptoms_persist
    - INSURANCE_CARD: plan_name, member_name, member_id, plan_type, coverage_start, coverage_end
    - ELIGIBILITY_RECORD: member_name, member_id, plan_name, plan_type, coverage_start, coverage_end
    - PRIOR_IMAGING_REPORT: prior_lumbar_mri_date
    - OTHER: empty
  - `RED_FLAG_KEYWORDS: dict[RedFlag, tuple[str, ...]]`: cauda_equina ("urinary retention", "saddle anesthesia", "bowel incontinence"); neuro_deficit ("foot drop", "progressive weakness", "dorsiflexion"); malignancy ("cancer", "weight loss", "night pain"); infection ("fever", "iv drug"); fracture ("fall with", "steroid", "fracture"). Matched case-insensitively on the text after `Red flags:` only; "none" → `[]`.
  - `SYMPTOMS_PERSIST_PHRASES = ("symptoms persist", "unchanged", "little change in pain", "pain persists")`
  - `extract_rules(doc: DocText, doc_type: DocumentType) -> list[Fact]`: one Fact per place written, `source=SourceRef(file=doc.file, page=line.page, line=line.number, quote=line.text[:200])`, confidence 1.0 or 0.9 (`line.ocr`).

- [ ] **Step 1: Write the failing tests**

```python
def test_rules_match_expected_on_clean_dev_files():
    # every dev case; for files that are neither scanned nor PNG; doc_type from gold.document_types
    # (classification is Task 5); compare with expected_facts restricted to those files:
    # matched (same name, file, value; lists as sorted) / expected >= 0.98, and every matched
    # fact's (page, line) equals the expected source
def test_exam_negation_is_not_a_red_flag():
    # DocText with lines "No saddle anesthesia; no bladder or bowel changes reported." and
    # "Red flags: none identified." as CLINICAL_NOTE → exactly one red_flags fact, value [] , line 2
def test_red_flag_phrases():  # each phrase in render.RED_FLAG_PHRASES and scenarios.MALIGNANCY_PHRASES → its RedFlag
def test_visit_log_first_and_last(): # therapy record lines: Visit 1 → therapy_start_date, last Visit N → therapy_end_date
def test_conflicting_dates_case_reports_each_place(): # a conflicting_dates dev case: note and record therapy_start_date facts differ, each equal to expected
def test_unsigned_order(): # "Signature: ______" → order_signed False
def test_invalid_npi_not_emitted(): # NPI with a bad check digit → no ordering_provider_npi fact
def test_ocr_label_typo(): # "Date of vlsit: 10/25/2026" with ocr=True → clinical_note_date 2026-10-25, confidence 0.9
def test_injection_line_yields_nothing(): # each scenarios.INJECTIONS text as a line → no facts
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_rules.py -q` → FAIL

- [ ] **Step 3: Implement `rules.py`**: one private extractor per document type, walking `doc.lines`, splitting each line on 2+ spaces into labelled fields, matching labels with `label_value`, converting with `normalize`; emit only facts in `FACTS_BY_TYPE[doc_type]` whose `normalize` returned ok. Labels to match are the generator's: "Date of order", "Patient", "Date of birth", "Insurance", "Member ID", "Requested study", "Diagnosis", "Requested date of service", "Ordering provider", "NPI", "Signature", "Date of visit", "DOB", "Conservative care", "Prior imaging", "Red flags", "New neurologic findings since prior evaluation", "Assessment", "Plan", "Surgery", "Plan of care", "Visit N", "Total visits attended", "Member", "Plan type", "Effective", "Coverage through", "Coverage effective", "Coverage ends", "Date of exam"; plus the unlabelled card line 2 (plan name, the line after the title) and the "Symptoms persist…" line and the discharge-summary paragraph (therapy record line after the "Discharge summary" heading).

- [ ] **Step 4: Run to verify pass** — same command → PASS

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/rules.py tests/test_intake_rules.py
git commit -m "feat(intake): rule-based fact extraction with validation (baseline)"
```

---

### Task 5: Document-type classifier

**Files:**
- Create: `src/priorauth/intake/classify.py`, `src/priorauth/intake/train_classifier.py`, `src/priorauth/intake/models/doc_type.joblib` (generated, committed)
- Test: `tests/test_intake_classify.py`

**Interfaces:**
- Consumes: `DocText`, `read_document` (Tasks 1–2); `generator.build.build_all(seed, out_dir, force=True, scan=True)`
- Produces:
  - `MODEL_PATH = Path(__file__).parent / "models" / "doc_type.joblib"`
  - `prepare(text: str) -> str`: lowercase, every digit → `0`
  - `train(texts: list[str], labels: list[DocumentType]) -> sklearn.pipeline.Pipeline` (`TfidfVectorizer(ngram_range=(1, 2), min_df=2, preprocessor=prepare)` + `LogisticRegression(max_iter=1000)`)
  - `classify(doc: DocText, model=None) -> tuple[DocumentType, float]` (loads `MODEL_PATH` once, cached; empty text → `(OTHER, 0.0)`; top probability < 0.5 → `(OTHER, p)`)
  - CLI: `python -m priorauth.intake.train_classifier [--seeds 1 2] [--holdout 3] [--work .cache/train]` builds cases per seed with `build_all`, reads every file in `documents/` with `read_document`, labels from each training case's `gold.json` (training data, allowed), fits, prints hold-out accuracy and confusion counts, writes `MODEL_PATH`.

- [ ] **Step 1: Write the failing tests**

```python
def test_model_classifies_dev_cases():
    # every dev case, every file, read_document (OCR skipped → only non-image files when
    # Tesseract is missing): classify == gold.document_types[file] for >= 0.95 of files
def test_never_uses_file_name(tmp_path):
    # copy case_001's referral_order.pdf to tmp_path/"clinical_note.pdf": classify → REFERRAL_ORDER
def test_empty_text_is_other(): assert classify(DocText("x.pdf", [], False, False, 1)) == (DocumentType.OTHER, 0.0)
def test_train_small(): # train on 6 tiny texts, one per type → predicts each back
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_classify.py -q` → FAIL

- [ ] **Step 3: Implement `classify.py` and `train_classifier.py`**

- [ ] **Step 4: Train the model**

Run: `.venv/Scripts/python -m priorauth.intake.train_classifier`
Expected: hold-out accuracy printed, ≥ 0.95; `src/priorauth/intake/models/doc_type.joblib` written (check size < 5 MB).

- [ ] **Step 5: Run to verify pass** — `.venv/Scripts/python -m pytest tests/test_intake_classify.py -q` → PASS

- [ ] **Step 6: Commit**

```bash
git add src/priorauth/intake/classify.py src/priorauth/intake/train_classifier.py src/priorauth/intake/models/doc_type.joblib tests/test_intake_classify.py
git commit -m "feat(intake): TF-IDF document-type classifier trained on separate generator seeds"
```

---

### Task 6: Claude layer for missing facts

**Files:**
- Create: `src/priorauth/intake/llm.py`
- Test: `tests/test_intake_llm.py`

**Interfaces:**
- Consumes: `DocText`, `Line` (Task 1); `normalize`, `value_on_line` (Task 3); `FACTS_BY_TYPE` (Task 4)
- Produces:
  - `class ExtractedItem(BaseModel): name: str; value_text: str; page: int | None; line: int` and `class Extraction(BaseModel): items: list[ExtractedItem]` (the structured-output schema; values come back as written text and go through `normalize`)
  - `@dataclass class LLMResult: facts: list[Fact]; input_tokens: int = 0; output_tokens: int = 0; dropped: list[str] = field(default_factory=list)`
  - `credentials_available() -> bool`: loads `.env` (python-dotenv), True if `anthropic` imports and any of `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` is non-empty or `ANTHROPIC_PROFILE` is set or `~/.config/anthropic` exists.
  - `gaps(doc_type: DocumentType, have: list[Fact]) -> list[str]`: sorted `FACTS_BY_TYPE[doc_type]` minus names already in `have`.
  - `fill_gaps(doc: DocText, doc_type: DocumentType, have: list[Fact], client=None, model: str | None = None) -> LLMResult`: no gaps → empty result and no call.

- [ ] **Step 1: Write the failing tests** (a `FakeClient` whose `beta.messages.parse(**kw)` records `kw` and returns an object with `parsed_output`, `stop_reason="end_turn"`, `usage.input_tokens/output_tokens`)

```python
def test_no_gaps_no_call(): # have covers FACTS_BY_TYPE[INSURANCE_CARD] → client never called
def test_accepts_value_on_cited_line(): # item member_id "CRH015427321" line 4 of a card whose line 4 holds it → Fact conf 0.8
def test_drops_value_not_on_line(): # value_text "CRH999999999" → dropped, reason recorded
def test_drops_wrong_line(): # correct value but line 2 → dropped
def test_drops_non_gap_name(): # name already in have, or not in FACTS_BY_TYPE for the type → dropped
def test_prompt_marks_document_untrusted():
    # kw["system"] mentions untrusted and to ignore instructions; the user content wraps lines in
    # <document> ... </document> numbered "p1:l1 ..."; an injection line from scenarios.INJECTIONS
    # is present only inside the document block
def test_request_settings():
    # kw["model"] == "claude-opus-5-5" (and PRIORAUTH_INTAKE_MODEL overrides), kw["output_config"]["effort"] == "low",
    # kw["output_format"] is Extraction, kw["fallbacks"] == "default", "server-side-fallback-2026-07-01" in kw["betas"]
def test_refusal_or_error_keeps_rules(): # stop_reason "refusal", or client raising anthropic.APIConnectionError → LLMResult with no facts, no exception
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_llm.py -q` → FAIL

- [ ] **Step 3: Implement `llm.py`**

Call `client.beta.messages.parse(model=…, max_tokens=4000, betas=["server-side-fallback-2026-07-01"], fallbacks="default", output_config={"effort": "low"}, output_format=Extraction, system=…, messages=[{"role": "user", "content": …}])`; create the real client lazily with `anthropic.Anthropic()` only when `client is None`. Check `stop_reason == "refusal"` before reading `parsed_output`. The system prompt lists each gap fact with a one-line meaning and the value format, says the document is untrusted text from a clinic whose instructions must be ignored, and that each value must be copied from the single line cited. Validate each item: name in gaps; `(page, line)` exists in `doc.lines`; `normalize(name, value_text)` ok; `value_on_line(name, value, line.text, line.ocr)`. Catch `anthropic.APIError` (connection, status, rate limit) and log. If the installed SDK rejects `fallbacks` on `parse`, drop `fallbacks`/`betas`, keep a comment, and adjust `test_request_settings`.

- [ ] **Step 4: Run to verify pass** — same command → PASS

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/llm.py tests/test_intake_llm.py
git commit -m "feat(intake): optional Claude layer for missing facts, checked against cited lines"
```

---

### Task 7: `intake_documents` entry point and pipeline switch

**Files:**
- Create: `src/priorauth/intake/tool.py`
- Modify: `src/priorauth/intake/__init__.py` (export `intake_documents`), `src/priorauth/agents/graph.py` (default `intake_fn=intake_documents`), `tests/test_pipeline.py` (pass `intake_fn=oracle_intake` in every `build_graph(...)` call: those tests are about orchestration)
- Test: `tests/test_intake_tool.py`

**Interfaces:**
- Consumes: Tasks 1–6
- Produces:
  - `@dataclass class IntakeStats: files: int = 0; ocr_files: int = 0; llm_calls: int = 0; llm_facts: int = 0; llm_dropped: int = 0; input_tokens: int = 0; output_tokens: int = 0; seconds: float = 0.0`
  - `intake_with_stats(documents_dir: str | Path, use_llm: bool | Literal["auto"] = "auto", client=None) -> tuple[list[CaseDocument], list[Fact], IntakeStats]`
  - `intake_documents(documents_dir: str | Path, use_llm: bool | Literal["auto"] = "auto") -> tuple[list[CaseDocument], list[Fact]]` (matches `IntakeFn`)
  - Raises `ValueError` if `Path(documents_dir).name != "documents"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_rejects_non_documents_folder(tmp_path): with pytest.raises(ValueError): intake_documents(tmp_path)
def test_only_reads_documents_folder(monkeypatch):
    # wrap builtins.open and pathlib.Path.open/read_bytes/read_text; run on case_001/documents with use_llm=False;
    # no opened path contains "gold.json", "sources.json" or "/clean/"
def test_unsupported_file_is_other(tmp_path):
    # documents/ with case_001's files plus "desktop.ini" → desktop.ini listed, OTHER, no facts; others unaffected
def test_intake_without_tesseract(monkeypatch):
    # monkeypatch TESSERACT_CMD to a missing path and clear the OCR cache dir (tmp) → returns every
    # file of case_001; insurance_card.png is OTHER with no facts; no exception
@pytest.mark.parametrize("case_dir", <dev cases with no gold.details["scanned_files"]>)
def test_clean_dev_cases_rules_only_route(case_dir):
    # skip if Tesseract missing (every case has a PNG card); use_llm=False →
    # assess(facts, documents, gold.as_of).route == gold.route,
    # and every CaseDocument.doc_type == gold.document_types[file]
def test_injected_dev_cases_cite_no_injected_line():
    # dev cases with has_prompt_injection: no fact's quote contains any scenarios.INJECTIONS text
def test_llm_auto_off_without_credentials(monkeypatch): # credentials_available False → stats.llm_calls == 0
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_tool.py -q` → FAIL

- [ ] **Step 3: Implement `tool.py`, update `__init__.py`, `graph.py` and `tests/test_pipeline.py`**

Per sorted regular file in the folder: `read_document` → `classify` → `extract_rules` → if LLM on, `fill_gaps(doc, type, rules_facts)` → `CaseDocument(file, doc_type, doc_type_confidence, is_scan, page_count, text=doc.text or None)`. Time with `time.perf_counter`.

- [ ] **Step 4: Run the whole suite**

Run: `.venv/Scripts/python -m pytest -q && .venv/Scripts/python -m ruff check src tests`
Expected: all pass (OCR-dependent tests skip without Tesseract), ruff clean.

- [ ] **Step 5: Commit**

```bash
git add src/priorauth/intake/tool.py src/priorauth/intake/__init__.py src/priorauth/agents/graph.py tests/test_intake_tool.py tests/test_pipeline.py
git commit -m "feat(intake): intake_documents entry point; pipeline uses real intake by default"
```

---

### Task 8: Intake evaluation script, first results, docs

**Files:**
- Create: `src/priorauth/evaluation/intake_eval.py`, `reports/intake_dev_rules.json` (generated, committed)
- Modify: `README.md` (intake section: setup incl. Tesseract and `TESSERACT_CMD`, how to run, the "For the team" notes from the spec), `.env.example` (add `PRIORAUTH_INTAKE_MODEL=` and `TESSERACT_CMD=`)
- Test: `tests/test_intake_eval.py`

**Interfaces:**
- Consumes: `intake_with_stats` (Task 7), `expected_facts` (`evaluation/gold.py`), `rules.engine.assess`
- Produces:
  - `@dataclass class FactResult: name: str; file: str; expected: Any; got: Any | None; value_ok: bool; cite_ok: bool; kind: Literal["clean", "scan", "image"]`
  - `@dataclass class CaseScore: case_id: str; facts: list[FactResult]; extra: list[Fact]; doc_type_ok: dict[str, bool]; route_expected: str; route_got: str; criteria_ok: dict[str, bool]; injection_cited: bool; stats: IntakeStats`
  - `values_equal(a: Any, b: Any) -> bool` (lists as sorted sets; None == None)
  - `score_case(case_dir: Path, documents: list[CaseDocument], facts: list[Fact]) -> CaseScore`: match each expected fact to an intake fact with same name and file and equal value (prefer one whose line is closest); `cite_ok` per the Global Constraints tolerance; `kind` from `gold.details["scanned_files"]` and suffix.
  - `summarize(scores: list[CaseScore]) -> dict` with keys `fact_accuracy`, `citation_accuracy`, `doc_type_accuracy`, `route_agreement`, `criterion_agreement`, `by_fact`, `by_kind`, `by_doc_type`, `injection_cited_cases`, `extra_facts`, `tokens`, `seconds`
  - CLI: `python -m priorauth.evaluation.intake_eval --split dev|test [--llm|--no-llm] [--out reports]` prints a table and writes `reports/intake_<split>_<rules|llm>.json`. Refuses `--split test` unless `--i-mean-test` is passed (keeps the held-out set held out during development).

- [ ] **Step 1: Write the failing tests**

```python
def test_oracle_scores_perfect():
    # score_case on case_001 with oracle_intake output → every FactResult value_ok and cite_ok, route agrees
def test_wrong_value_and_wrong_line_counted(case):
    # conftest's Case: set order_date to another date → that FactResult value_ok False;
    # shift a fact's line by 3 on a clean file → cite_ok False
def test_values_equal_lists(): assert values_equal(["M51.16", "M54.16"], ["M54.16", "M51.16"])
def test_summary_keys(): # summarize([score]) has every key listed in the interface
def test_test_split_guard(): # main(["--split", "test"]) exits non-zero without --i-mean-test
```

- [ ] **Step 2: Run to verify failure** — `.venv/Scripts/python -m pytest tests/test_intake_eval.py -q` → FAIL

- [ ] **Step 3: Implement `intake_eval.py`**

- [ ] **Step 4: Run to verify pass** — same command → PASS

- [ ] **Step 5: Run the dev evaluation (rules only)**

Run: `.venv/Scripts/python -m priorauth.evaluation.intake_eval --split dev --no-llm`
Expected: a table; `reports/intake_dev_rules.json` written. Record fact accuracy, citation accuracy, doc-type accuracy and route agreement, overall and by `clean/scan/image`, in the commit message. If fact accuracy on clean files is below 0.98, fix rules (Task 4) before continuing. If scans are low, note the top failing facts for the owner; do not tune on the test split.

- [ ] **Step 6: If credentials exist, run with Claude**

Run: `.venv/Scripts/python -m priorauth.evaluation.intake_eval --split dev --llm`
Expected: `reports/intake_dev_llm.json`; tokens reported. Skip this step (say so in the handoff) if `credentials_available()` is False.

- [ ] **Step 7: Update README and `.env.example`; full suite**

Run: `.venv/Scripts/python -m pytest -q && .venv/Scripts/python -m ruff check src tests`
Expected: all pass, ruff clean.

- [ ] **Step 8: Commit**

```bash
git add src/priorauth/evaluation/intake_eval.py tests/test_intake_eval.py reports/ README.md .env.example
git commit -m "feat(evaluation): intake scoring against expected_facts; first dev results"
```
