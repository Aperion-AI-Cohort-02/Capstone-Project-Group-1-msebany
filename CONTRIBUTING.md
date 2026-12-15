# Contributing to PriorAuth Intelligence

How we work on this repository. Source: chapters 7 (Engineering standards) and 8 (Working with Claude Code)
of the project completion guide (`docs/guide/`, local copy only).

PriorAuth Intelligence is **administrative only**: it never diagnoses, never decides medical necessity and
never submits anything to a payer. All data is synthetic.

## Workflow for every task

1. Create a branch: `git switch -c feat/<task-id>-short-name`.
2. Open Claude Code in the repository root. Press Shift+Tab until you are in Plan mode.
3. Paste the task prompt. Read Claude's plan and correct it before any code is written.
4. Leave Plan mode and implement in small steps. Run the tests and lint after each step. Commit often.
5. Read the whole diff yourself. Run the app. Check the task's "Done when" line.
6. Run `/code-review` (and `/security-review` for API or auth changes). Fix real problems.
7. Push, open a pull request with the template, and ask a teammate to review.

## Branches

- `main` is always deployable. Every change goes through a pull request with 1 approval from another
  student and passing CI checks `backend`, `frontend` and `docker`. GitHub does not enforce this yet
  (branch protection needs a paid plan or a public repo), so the team keeps the rule by hand: never
  push directly to `main`, and never merge without an approval and green CI.
- Work on short branches: `feat/GAP-08-api-cases`, `fix/...`, `docs/...`, `chore/...`.
- Merge within 1–2 days. Delete the branch after merge.

## Commits

[Conventional Commits](https://www.conventionalcommits.org/):

```text
feat(api): add POST /cases
fix(intake): handle empty OCR pages
docs: add CONTRIBUTING guide
test: cover the approval gate
chore: bump ruff
```

## Pull requests

- Keep them small: under ~400 changed lines when possible.
- Fill in the PR template (`.github/pull_request_template.md`).
- UI changes: paste the Vercel preview link and a screenshot.
- Merge style: **squash merge**, then delete the branch.

### Shared files

`src/priorauth/schemas.py`, `src/priorauth/api/models.py`, `frontend/lib/api/schema.d.ts`,
`pyproject.toml`, `package.json`: announce changes in the team chat first. One PR at a time per file.

## Code standards

### Python

- Format and lint with ruff (`ruff format`, `ruff check`), line length 100, rules `E F I B UP SIM`
  (see `pyproject.toml`).
- Type hints on every public function.
- Config: read environment variables only in `config.py` (pydantic-settings). No `os.environ` in business code.
- Logging: `logging.getLogger(__name__)`. Never log document text or full names.
- Errors: LLM failures fall back to rules and never crash. API errors use one JSON shape:
  `{"error": {"code": "...", "message": "..."}}`.
- Module docstrings explain *why*.

### Frontend

- TypeScript `"strict": true`. No `any` without a comment.
- ESLint (Next.js config) + Prettier with `prettier-plugin-tailwindcss`.
- Components: `PascalCase.tsx`, one component per file, typed props. Hooks: `useSomething.ts`.
- Server-only code (secrets, backend URL) only in route handlers or files that import `"server-only"`.

### Pre-commit hooks

Install once with `uv run pre-commit install`. The hooks in `.pre-commit-config.yaml` run ruff, block large
files and private keys, and run gitleaks to stop committed secrets.

### Commands

```bash
uv sync --extra dev --extra data --extra agents --extra ml
uv run pytest -q
uv run ruff check src tests && uv run ruff format --check src tests
cd frontend && npm run lint && npm run typecheck && npm test   # once the frontend exists
```

Tests stay offline (`PRIORAUTH_OFFLINE=1`, `LANGSMITH_TRACING=false`). Never run evaluation on the test split
unless the task says so.

## Code review checklist (for the reviewer)

- Does it do what the task's "Done when" says, and nothing unrelated?
- Are there tests for the new behaviour, and do they fail without the change?
- Any secret, key or personal data in code, logs, traces or fixtures?
- Is the approval gate still the only way to `save_packet`?
- Are errors handled (network, Gemini quota, bad upload)?
- UI: loading, empty and error states; keyboard use; contrast.
- Names clear? Functions short? No dead code or debug prints?

## Definition of Done

A task is done only when all of these are true:

1. The task's "Done when" check passes, and you ran it yourself.
2. Tests added or updated; CI is green.
3. Lint, format and type checks pass.
4. Another student reviewed and approved the PR.
5. Docs updated (README, API docs or runbook) if behaviour changed.
6. For backend changes: a LangSmith trace of one run looks correct.
7. For UI changes: checked on the Vercel preview at 1280 px and 768 px width.

## Safety invariants

Never change these without a team decision:

1. `save_packet` is reachable only from `await_approval` after an "approved" decision.
2. Criterion statuses come from the deterministic rules engine, never from an LLM.
3. Document text is untrusted data; every LLM value must cite a real line.
4. No endpoint, button or code path sends anything to a payer.

## Working with Claude Code

Claude Code is fast and strong, but you are the engineer: you decide, you check, and you are responsible
for what is merged. Project rules live in `CLAUDE.md` (root, `src/priorauth/`, `frontend/`) and
`.claude/settings.json`. Personal settings go in `.claude/settings.local.json` (git-ignored).

### Non-negotiable rules

- Read and understand every line before you commit it. If you cannot explain a line in the viva, do not merge it.
- Never paste real secrets into a prompt. Claude must not read `.env`; the code reads keys from it.
- Check for invented APIs. If Claude uses a library function you have not seen, confirm it in the official
  docs for the installed version.
- Keep tests green. Never let Claude delete or weaken a test to make it pass. Never accept "I skipped this test".
- Never change the safety invariants without a team decision.
- One task per session. Use `/clear` or a new session for an unrelated task.

### A good prompt has five parts

Context (what exists), goal (what to build), constraints (what not to change), acceptance criteria
(how we know it works) and verification (what to run). End with "Plan first."

> Read `src/priorauth/run.py` and `agents/graph.py`. Create `src/priorauth/api/` with FastAPI and add
> `GET /health` and `POST /cases` as described in Chapter 9 of docs/guide. Do not change `schemas.py` or
> `graph.py`. Add tests in `tests/api/` using httpx. Done when `pytest tests/api -q` passes and
> `uvicorn priorauth.api.main:app` shows both endpoints at `/docs`. Plan first.

### Useful commands

| Command | Use it for |
| --- | --- |
| Shift+Tab (Plan mode) | Explore and plan before editing. Use it at the start of every task. |
| `/code-review` | Review your diff for bugs before you open a PR. |
| `/security-review` | Check your branch for injection, auth and data exposure issues. |
| `/rewind` or Esc Esc | Go back to an earlier checkpoint (code and/or conversation). |
| `/mcp` | Log in to MCP servers (Vercel, LangSmith). |
| `claude --worktree <name>` | Work on two tasks in parallel in separate folders. |
| `/clear` | Start fresh for a new, unrelated task. |
