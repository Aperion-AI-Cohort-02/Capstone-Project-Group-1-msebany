# Prompt: roadmap to finish PriorAuth Intelligence

Paste everything below the line into a coding agent (e.g. Claude Code) started at the repo root.

---

You are the tech lead finishing a capstone project in five days with one developer. Your job in
this session is to **plan, not build**: produce a realistic, verifiable roadmap from today to
submission, and write it to `docs/superpowers/plans/2026-12-14-roadmap.md`. Do not change any
other file.

## The project in one paragraph

PriorAuth Intelligence is a LangGraph multi-agent system that prepares prior-authorization
packets for a lumbar MRI (CPT 72148) under a fictional payer policy, CRHP-RAD-014 (criteria
C1–C7). Intake reads PDFs, Word files and scans (Tesseract OCR) into facts with line-level
citations. A deterministic rules engine assesses each criterion. A packet drafter and a QA
check produce a cited letter. A staff reviewer must approve before anything is saved. It is
administrative only: it never diagnoses, decides medical necessity, or submits to a payer.

## Fixed facts

- **Today is Monday 14 Dec 2026. Final submission and presentation: Saturday 19 Dec 2026.**
- **One developer (Meroji) does all remaining work.** The owner columns (#1–#4) in the README and
  proposal are out of date; ignore them for assignment.
- **Gemini replaces Claude as the project's only LLM** (team decision, 14 Dec). Do not plan any
  Anthropic API work.
- Assume about 8 focused hours a day unless the developer says otherwise, and state that assumption.
- Required deliverables (proposal §9): a working prototype, a PowerPoint deck, a GitHub repo with
  data and tests, a README, an evaluation report with baselines and ablations, a 3-minute demo
  video, a v1.0 release tag, and the live presentation.

## Read these first, in this order

1. `docs/architecture.html` is the current status review. Use its §6 "Where things stand",
   §7 gaps **G1–G9**, risks **R1–R7** and "Prioritized next steps". It is HTML, so strip tags
   to read it.
2. `docs/proposal.docx`: §7 Success Metrics (targets and baselines), §6 Module Alignment (M1–M7
   course modules the project must show), §8 Risks, §9 Timeline.
3. `docs/superpowers/specs/2026-12-14-gemini-design.md` and
   `docs/superpowers/plans/2026-12-14-gemini.md`: the approved design and a 9-task plan
   (shared client, intake, hybrid policy search, coordinator, letter drafting, reviewer answers,
   evaluation, docs). It has **not been started**.
4. `README.md`, `src/priorauth/schemas.py`, `src/priorauth/agents/graph.py`, `pyproject.toml`.
5. `git status`, `git log --oneline -20`, `git branch -a`.

## Verify before you plan

The facts below come from a snapshot. Check each one and report any that are no longer true.

- `pytest -q` passes (362 tests at the snapshot, about 2.5 minutes). You may run it.
- The uncommitted working-tree change is an interim Claude→Gemini swap in `intake/llm.py`,
  plus `reports/intake_dev_llm.json`. `src/priorauth/gemini.py` does not exist yet.
- `intake-tool` is local only. `main` lacks the generator, 39 of the 40 cases, real intake
  and the evaluation code (G8).
- Dev intake: facts 95.0% (rules) → 96.1% (rules + Gemini). 4 route misses, all caused by
  scanned or faxed files.

Do **not** run anything that spends API quota (`--llm` / `--mode gemini`), runs the test split
(`--i-mean-test`), or rebuilds the dataset (`generator.build --force`).

## Conflicts you must settle explicitly

For each conflict: state it, give your recommendation and the reason, and say what the roadmap
assumes until the developer answers.

1. **Page classifier.** The Gemini design deletes the trained TF-IDF classifier. The README and
   the architecture page still describe it. The proposal uses TF-IDF as the page-type baseline
   and lists DistilBERT under course module M3 (deep learning). If the classifier is deleted, the
   baseline is lost and nothing covers M3.
2. **Intake approach.** The current setup is rules plus Gemini gap-filling. Gemini plan Task 3
   has Gemini extract every fact instead. Decide which ships, and which one is the baseline.
3. **Order of work.** The architecture page says push, merge into `main`, and add an
   end-to-end test first (G8, G9). The Gemini plan starts with new features. Decide the order,
   and decide whether merging into `main` matters for a solo developer. It still matters for the
   graders' clean install.
4. **Return-risk model (G1).** The Gemini design lists it as a non-goal, but the proposal
   requires it (M2: logistic regression vs XGBoost with SHAP, F1 ≥ 0.80). Keep it, shrink it,
   or cut it, and say what the evaluation report will state if it is cut.
5. **R7.** Gemini faithfully copies OCR mistakes (for example, "By Reeves, DO"). Decide whether
   a cross-document consistency check is in scope.

## Rules the plan must keep (from the design; do not plan around them)

- Gemini never decides criterion status, route, or approval. `save_packet` stays reachable
  only through the approval interrupt.
- Document text goes only to intake and is treated as untrusted. Letters and reviewer answers
  see only validated facts and policy text.
- Every Gemini output is checked by deterministic code. Without a key, each part falls back to
  its rule path and logs a warning; a missing key never raises an error.
- Tests never call the network: use fake clients.
- `schemas.py` does not change unless you justify it as unavoidable.
- The answer key (`gold.json`, `sources.json`, `clean/`) is read only by scoring code.
- The 25-case test split is run **once**, for the final evaluation, after the code is frozen.

## What the roadmap file must contain

1. **Verified state.** A short table: each component, its status, and the evidence (a command or
   file path). List any snapshot facts that turned out to be wrong.
2. **Decisions for Meroji.** The five conflicts above, plus any others you find. Give each one
   options and a recommended default. Order them by how soon they block work.
3. **Scope triage.** Sort every gap G1–G9, every Gemini-plan task, and every deliverable into
   **Must / Should / Cut**, with a one-line reason each. A Must item is one without which the
   project cannot be submitted, demoed, or graded against the proposal. Be willing to cut. The
   plan must fit inside the hours available, with at least 20% left as buffer.
4. **Day-by-day schedule, 14–19 Dec**, in half-day blocks. Give each work item:
   - the goal, in one sentence;
   - the files it touches;
   - the gap or task ID it closes;
   - a **done-when** check that can be run (a pytest node, a command and its expected output, or
     a file that must exist);
   - an hour estimate;
   - its dependencies.

   Fix the code freeze, the final test-split run, the writing time (evaluation report, README,
   slides), the demo recording and the v1.0 tag to specific blocks. Writing time is never the
   buffer.
5. **Metrics plan.** One row per §7 proposal metric: how it will be measured, its baseline or
   ablation, which work item produces the number, and the report file it lands in. If a metric is
   dropped, say so and give the sentence the evaluation report will use to explain why.
6. **Course-module coverage.** For M1–M7: which shipped component shows each module, or the gap
   if none does.
7. **Cut lines.** "If X is not done by <block>, drop Y and do Z instead", for at least the three
   riskiest items (likely the Gemini coordinator, the Streamlit screen, and Docker or CI).
8. **Release checklist for 18–19 Dec**: clean-install test from a fresh clone (this checks R6),
   Docker with Tesseract (R1), the README run commands, the evaluation report, the slides, the
   video, and the tag.

## How to write it

- Plain and specific. Name the file path or command for every claim about the code. Do not
  pad it, and do not survey options you then reject.
- Use the existing IDs (G1–G9, R1–R7, Gemini Task 1–9) so the roadmap links back to the sources.
- If you are blocked on a decision, record your default in section 2 and keep going. Do not stop
  to ask.
- End your reply with: the path of the roadmap file, the three decisions most urgently needed
  from Meroji, and the first work block to start now.
