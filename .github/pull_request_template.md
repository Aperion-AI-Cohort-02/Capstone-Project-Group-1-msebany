## What and why

Closes GAP-__ . One or two sentences.

Done when: <!-- paste the task's "Done when" line -->

## How I tested

- [ ] `uv run pytest -q` passes locally
- [ ] `uv run ruff check src tests && uv run ruff format --check src tests` is clean
- [ ] Frontend (if touched): `npm run lint && npm run typecheck && npm test`
- [ ] I ran the app and checked the "Done when" line myself
- [ ] Backend change: one LangSmith trace looks correct (link: )
- [ ] UI change: checked at 1280 px and 768 px

## Screenshots / preview link (UI changes)

## Checklist

- [ ] I read every line of the diff (including code written by Claude)
- [ ] No secrets, no real personal data (code, logs, traces, fixtures)
- [ ] No test deleted, skipped or weakened
- [ ] Safety invariants unchanged (or link to the team decision)
- [ ] Shared files (`schemas.py`, `api/models.py`, `schema.d.ts`, `pyproject.toml`, `package.json`) unchanged, or the change was announced in the team chat
- [ ] Docs / README updated if behaviour changed
