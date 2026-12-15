# Gemini everywhere: design

Date: 2026-12-14. Owner: Meroji (sole developer from now on). Branch: `intake-tool`
(continues the intake work). Supersedes the Claude layer and the trained document-type
classifier in `2026-12-14-intake-tool-design.md`; everything else in that design stands.

## Why

The owner has no Claude API access and works alone. The project's AI parts move to Google
Gemini, using one Gemini API key. "Everything" means every part where the proposal puts a
language model: intake (document type and facts), policy search (embeddings), the Case
Coordinator's next-step choice, letter drafting with the QA loop, and answers to the
staff reviewer. The parts that must stay deterministic for safety stay as code.

## Goals

1. One shared Gemini client (`src/priorauth/gemini.py`) used by every part: key lookup,
   JSON-schema answers, embeddings, token counting, errors never crash a run.
2. **Intake:** Gemini reads each document's numbered text lines and returns its type and
   every fact it states, each citing a line. Every value is validated and checked against
   its cited line exactly as before (`normalize`, `value_on_line`, wrapped blocks); anything
   unsupported is dropped. The rules extractor stays as the baseline mode.
3. **Remove** the trained classifier (`intake/classify.py`, `intake/train_classifier.py`,
   `intake/models/doc_type.joblib`, its tests) and the Claude layer (`intake/llm.py`, its
   tests, the `anthropic` dependency). Rules mode gets a keyword document-type rule
   (title/label lookup), which is also the page-type baseline.
4. **Policy search:** hybrid of BM25 and Gemini embeddings over the 24 clauses of
   CRHP-RAD-014, top 3 per query; BM25 alone is the baseline.
5. **Coordinator:** Gemini picks the next step from the steps that are valid in the current
   state; an invalid or failed answer falls back to the rule router, which is the baseline.
6. **Letter drafting:** Gemini writes the letter as claims citing numbered facts and policy
   clause IDs; the deterministic QA check is unchanged; on a QA failure Gemini redrafts
   seeing the issues (existing loop, max 3). The template drafter is the baseline.
7. **Reviewer answers:** at the approval prompt the reviewer can ask questions; Gemini
   answers from the case's facts, criterion results and policy clauses only, with
   citations that are checked.
8. Evaluation: intake `--mode rules|gemini`; a new agents evaluation reporting coordinator
   agreement with the rule router, first-draft and final QA pass rates, reviewer-answer
   citation validity, policy retrieval recall@3, and tokens.
9. Every test runs without a key (fake clients). Live runs need `GEMINI_API_KEY`.

## Non-goals

- Gemini reading page images (vision). Tesseract OCR stays (course module M4).
- Gemini deciding criterion status, the route, or approval. The rules engine and the
  approval interrupt stay deterministic.
- The Streamlit review screen and FastAPI service (still to come; they will call the same
  functions). The return-risk model (ML, not a language model).
- Dollar cost tracking (prices change; tokens are reported instead).

## Anti-goals

- Gemini output reaching state unchecked: every fact value must be on its cited line;
  every letter claim must pass QA; every reviewer citation must exist; every coordinator
  step must be valid for the state.
- Any path to `save_packet` other than the reviewer's approval.
- Document text acting as instructions: it is sent only to intake, wrapped and labelled
  untrusted. Letters and reviewer answers see validated facts and policy text, never raw
  document text.
- Reading the answer key (`gold.json`, `sources.json`, `clean/`) anywhere except scoring.

## Constraints and facts

- SDK `google-genai` (3.9 installed). Calls: `client.models.generate_content(model=...,
  contents=..., config=types.GenerateContentConfig(system_instruction=...,
  response_mime_type="application/json", response_json_schema=Model.model_json_schema(),
  temperature=0))`; answer text in `response.text`, parsed with `Model.model_validate_json`;
  tokens in `response.usage_metadata.prompt_token_count` / `candidates_token_count`.
  Embeddings: `client.models.embed_content(model=..., contents=[...])` →
  `response.embeddings[i].values`. Errors: `google.genai.errors.APIError`.
- Models (Google's list, 14 Dec 2026): `gemini-3.8-flash` is stable. Default generation
  model `gemini-3.8-flash`, override `PRIORAUTH_GEMINI_MODEL`; embedding model default
  `gemini-embedding-001`, override `PRIORAUTH_GEMINI_EMBED_MODEL`. Both names are checked
  with `client.models.list()` on the first live run; Google renames models often.
- Key: `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) from the environment, else read (not loaded)
  from `.env`. Google AI Studio issues keys.
- Without a key every part falls back to its rule-based version with one logged warning.
- `RunGuards.max_tokens` (200,000) is enforced by the coordinator in code; every Gemini
  call adds its tokens to `guards.tokens_used`.
- No change to `schemas.py` beyond what is listed under Design (none needed: `NextStep`
  already has `ANSWER_REVIEWER`, `CaseState` has `reviewer_chat`, `RunGuards` has
  `tokens_used`).

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | **Gemini as the main path in every part, rule versions kept as baselines and no-key fallbacks; deterministic checks on all Gemini output.** | Meets the proposal's comparisons for free; safe; runnable without a key. Two paths per part to keep. |
| B | Gemini only, rule versions deleted. | Less code, but no baselines for the evaluation and nothing runs without a key. |
| C | Gemini agent with tool calling driving the whole graph. | Closest to "agentic", but the approval gate and guards become prompt-level promises instead of code. |

The owner chose "Gemini does all of intake" and "rewrite coordinator, letters, reviewer
answers" on 14 December; A is the design that does that while keeping the safety rules.

## Design

### Shared client: `src/priorauth/gemini.py`

- `api_key() -> str | None`, `available() -> bool`, `client()` (cached `genai.Client`).
- `@dataclass Usage(input_tokens=0, output_tokens=0, calls=0)` with `add(other)`.
- `generate_json(prompt, schema, system, *, client=None, model=None) -> tuple[T | None, Usage]`:
  one request as above; any exception or invalid JSON → `(None, usage)` and a warning.
- `embed(texts, *, client=None, model=None) -> list[list[float]] | None`.

### Intake (`intake/gemini_intake.py`, replaces `intake/llm.py`)

One request per document. Input: the numbered lines (`p1:l4 …`, untrusted, inside
`<document>`), the six document types with one-line descriptions, and every fact name with
its meaning and format. Output schema: `{doc_type, facts: [{name, value_text, page, line}]}`.
Checks as before (name allowed for the returned type, line exists, normalises, value on the
line's block; cited at the block's first line); confidence 0.8. A file Gemini types as
`other` yields no facts. `tool.intake_with_stats(documents_dir, mode="auto"|"gemini"|"rules")`:
auto = gemini when a key exists. Rules mode uses `rules.detect_type(doc)` (keyword rule)
then `extract_rules`.

### Policy search (`policy/search.py`)

`search_policy(query, k=3, *, client=None) -> list[PolicyClause]`: BM25 (rank-bm25) over
clause text; when a key exists, also cosine similarity of Gemini embeddings (clause vectors
cached in `.cache/policy_embeddings.json`, keyed by model and policy text hash); scores
min-max normalised and averaged. The graph's `search_policy` node runs one query per
criterion (criterion title + the case's relevant facts) and stores the union.

### Coordinator (`agents/coordinator.py`)

`valid_steps(state) -> list[NextStep]`: the steps whose prerequisites hold (intake before
anything; policy and readiness before drafting; QA after a draft; await approval only after
QA passed; finish always). `gemini_next_step(state) -> (NextStep, reason, Usage)`: Gemini
sees a compact state summary and the valid steps and returns `{next_step, reason}`; a step
outside `valid_steps` or a failed call → the rule router's choice, recorded in
`state.errors` as "coordinator fallback". Step and token limits are checked in code before
asking Gemini.

### Letter drafting (`agents/gemini_packet.py`)

Input: route (from the rules engine, not changeable), criterion results with rationale,
missing documents, numbered facts `F1…Fn` (name, value, source label), relevant clauses,
and on a redraft the previous claims plus QA issues. Output: `{claims: [{text, facts: [F-ids],
clauses: [ids]}]}`. Code maps F-ids to `SourceRef`s (unknown ids dropped), assembles
`letter_text` from the header for the route plus the claim texts (so every claim is in the
letter), and returns a `Packet`. QA (`agents/qa.py`) is unchanged.

### Reviewer answers (`agents/reviewer.py`)

`answer_question(state, question) -> tuple[ReviewerMessage, Usage]`: context = facts
(`F` ids), criterion results, route, policy clauses found by `search_policy(question)`.
Output: `{answer, citations: ["F3", "C4.2", …]}`. Citations not in the context are removed;
if none remain, the answer is replaced with "I can't support an answer to that from this
case's records." The question never changes state except appending both messages to
`reviewer_chat` (via `graph.update_state`). `run.py` adds `q` at the approval prompt.

### Graph changes (`agents/graph.py`)

`build_graph(intake_fn=..., output_dir=..., checkpointer=None, use_gemini="auto")`. Nodes call
the Gemini versions when enabled, else the rule versions; every node adds its Gemini tokens to
`guards.tokens_used`. Edges, the interrupt and `save_packet` are unchanged.

### Evaluation

- `evaluation/intake_eval.py`: `--mode rules|gemini` replaces `--llm/--no-llm`.
- `evaluation/agents_eval.py --split dev [--gemini]`: per case, run the graph to the
  approval gate (oracle intake, so agent quality is measured separately from intake);
  report route agreement, coordinator agreement with the rule router step by step,
  first-draft QA pass, final QA pass, drafts per case, three fixed reviewer questions per
  case with citation validity, policy recall@3 (relevant = the clauses of the criterion
  queried), tokens. Writes `reports/agents_<split>_<mode>.json`.

## Calls made (for the owner to check)

1. Without a key, everything falls back to rules with a warning (not an error).
2. Agents evaluation uses oracle intake, so intake errors don't hide agent quality; the
   end-to-end number comes from running both.
3. Reviewer answers never see raw document text (injection safety); they see facts.
4. Letter claims cite facts by F-id, so a claim can only cite a fact that exists.
5. Hybrid score = mean of min-max-normalised BM25 and cosine scores.
6. Default models `gemini-3.8-flash` / `gemini-embedding-001`, checked on the first live run.
