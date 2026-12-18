# Reviewer accounts — decisions (ACC-00)

Answers to Chapter 0 "Decisions needed" of the Reviewer Accounts Guide v1.0 (17 Dec 2026).
The recommendation is what the ACC tasks and Appendix A prompts assume.

| ID | Question | Our answer | Reason | Date |
|----|----------|------------|--------|------|
| D1 | Minimum password length: 15 or 12 characters? (Ch. 7) | 15 (recommended) | NIST SP 800-63B-4 asks for at least 15 when the password is the only factor; we have no MFA (D9). A four-word passphrase is easy to type. | 2026-12-17 |
| D2 | Add a read-only `viewer` role now? (Ch. 3) | Yes, as SHOULD (recommended) | Cheap once roles exist; lets a teacher or demo guest see cases, packets and evaluation without being able to create, run, chat, give feedback or approve. | 2026-12-17 |
| D3 | May an admin also review and approve cases? (Ch. 3) | Yes (recommended) | Small team; every approval names the person and is in the audit log, so no separate reviewer accounts are needed. | 2026-12-17 |
| D4 | How do invite and reset emails reach people for the demo? (Ch. 8) | Both: copy-link always, Resend once a domain is verified (recommended) | Copy-link needs no setup and is the fallback when sending fails; real email (SPF/DKIM/DMARC) enables self-service reset. | 2026-12-17 |
| D5 | Keep `create_all()` or add Alembic now? (Ch. 2) | Keep `create_all()` (recommended) | This feature only adds new tables and never changes existing ones. Add Alembic before the first change to an existing table. | 2026-12-17 |
| D6 | Should chat messages record which person asked? (Ch. 9) | Yes, as audit event `case.chat_asked` (recommended) | Records who and when without changing the `chat` table (consistent with D5); question and answer text never go into the audit log. | 2026-12-17 |
| D7 | How long do we keep a deleted reviewer's name? (Ch. 5, 9) | For the life of the project (recommended) | "Who approved this?" must stay answerable (healthcare norm is at least 6 years). Anonymize-after-retention is LATER, with a retention rule set with compliance. The UI does not promise erasure. | 2026-12-17 |
| D8 | How fast must "Sign out everywhere" and "Disable" take effect? (Ch. 7) | At once for every API call; within 5 minutes for page loads with no API call (recommended) | FastAPI checks `session_version` on each call; Auth.js re-checks every 300 s, avoiding a backend call on every page load. | 2026-12-17 |
| D9 | Build MFA (authenticator-app codes) in this capstone? (Ch. 7, 11) | No, LATER (recommended) | Long passwords, lockout and the audit log come first; a separate `user_mfa` table can be added later without changing `users`. | 2026-12-17 |

## Prompts in Appendix A to edit

No edits because of a decision: every answer matches the recommendation.

One path edit, because `docs/guide/Reviewer_Accounts_Guide.html` does not exist (the guide is the
PDF `docs/guide/Reviewer_Accounts_Guide.pdf`, git-ignored like the rest of `docs/guide/`):

| Prompt | Replace | With |
|--------|---------|------|
| ACC-01 | `docs/guide/Reviewer_Accounts_Guide.html chapters 2 and 9` | `docs/guide/Reviewer_Accounts_Guide.pdf chapters 2 and 9` |

ACC-00 named the same path and is done. All other prompts say "guide chapter N" without a path,
so they can be pasted as written.

Per the ACC-00 Definition of Done, copy this table into the PR description of ACC-01.

## Decided during the build

| ID | Question | Our answer | Reason | Date |
|----|----------|------------|--------|------|
| B1 | ACC-04 makes every API route need `X-User-Id` and `X-Session-Version`, but the deployed Next.js proxy sends only `X-API-Key` and `X-Reviewer` until ACC-06. How does the backend behave in between? | A backend `AUTH_SOURCE` switch: `demo` (default) trusts `X-Reviewer` as a reviewer, as before accounts, and refuses admin-only permissions; `backend` enforces the users table on every request. | Guide ch. 12: every task merges with production working as today. A strict ACC-04 would answer 401 to every call from the live app until ACC-06 ships. | 2026-12-17 |
| B2 | ACC-17 waits for "one stable week" on `AUTH_SOURCE=backend` before deleting `DEMO_USERS` and the demo code. Keep the week? | No: a checklist in Production instead (docs/runbooks/accounts-switch.md step 4a), at least 2 hours after the switch | The project must be finished by 2026-12-18. The week guarded against slow problems, but with synthetic data and a small team few of them would show; the checklist runs each one on purpose (lockout, reset, disable, sign out everywhere, a redeploy, break-glass). Rollback before cleanup stays a variable change. | 2026-12-17 |

Prompts to edit because of B1:

| Prompt | Edit |
|--------|------|
| ACC-06 | The switch sets `AUTH_SOURCE=backend` on the **backend** too (same name as the Next.js variable), right **after** the frontend's: a backend still on `demo` ignores the new identity headers, but a backend on `backend` refuses a frontend that does not send them yet. |
| ACC-15 | The e2e backend starts with `AUTH_SOURCE=backend`. |
| ACC-17 | Part 2 starts when the step 4 checklist passes (B2), not after a week. Part 2 also removes the backend's `demo` path: `Settings.auth_source` and the demo branch of `api/deps.current_user`. In each environment the backend's `AUTH_SOURCE=backend` follows the frontend's, never the other way round. |
