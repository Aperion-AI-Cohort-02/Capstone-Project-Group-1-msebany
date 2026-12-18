# Runbook: switch sign-in to reviewer accounts (ACC-17)

Moves the deployed app from the old `DEMO_USERS` sign-in (`AUTH_SOURCE` unset = `demo`) to the
users table (`AUTH_SOURCE=backend`): Preview first, then Production, then clean up once the
step 4 checklist passes in Production. Source: Reviewer Accounts Guide ch. 12, decisions B1 and
B2 in
[docs/decisions/accounts.md](../decisions/accounts.md). Project setup (the two Vercel projects,
Neon, Blob, protection bypass) is in `docs/deploy/vercel.md` (P-41).

This page names variables, never their values. Secret values go straight from where they are
made (a password manager, `npx auth secret`) into the Vercel dashboard or a temporary shell
variable: never into a file in the repo, a chat or a ticket.

## Order in one line

0 preconditions → 1 production catches up (still demo) → 2 Preview switch → 3 Production switch
→ 4 checklist, then clean up → Part 2 PR (demo code removed) → 5 delete `AUTH_SOURCE`.

The rule for the two projects (decision B1): **switching on, the web goes first and the API
follows; switching back, the API goes first and the web follows.** A web on `backend` with an
API on `demo` still works (the API trusts `X-Reviewer` as a reviewer and only refuses admin
pages); a web on `demo` with an API on `backend` gets 401 on every call.

## Variables

`web` = Vercel project `priorauth-web`, `api` = `priorauth-api`. Changes reach only **new**
deployments: every step below says when to redeploy (Deployments → the newest deployment of
that environment → ⋯ → **Redeploy**).

| Variable | Project | Preview | Production | When |
|---|---|---|---|---|
| `AUTH_SOURCE` | web | `backend`, scoped to branch `acc17-switch` | `backend` | step 2 / step 3b |
| `AUTH_SECRET` | web | new value (Sensitive), scoped to branch `acc17-switch` | new value (Sensitive) | with `AUTH_SOURCE`; rotating it signs everyone out and ends every demo-era cookie |
| `AUTH_SOURCE` | api | `backend`, scoped to branch `acc17-switch` | `backend` | step 2 / step 3c, always **after** the web |
| `APP_BASE_URL` | api | the web preview's branch URL (`https://priorauth-web-git-acc17-switch-…vercel.app`, from the web deployment's Domains), scoped to branch `acc17-switch` | `https://priorauth-web.vercel.app` | step 2 / step 3c; start of invite and reset links |
| `PRIORAUTH_ENV` | api | `preview` (exists) | `production` (exists) | check only: anything but `local` turns e-mail off by default and blocks `console` mode |
| `EMAIL_MODE` | api | leave unset (= `off`) | leave unset (= `off`) | the admin copies invite and reset links; `resend` later (below) |
| `DEMO_USERS` | web | keep | keep | delete in step 4 (all environments, Development too) |
| `BACKEND_API_KEY`, `BACKEND_URL`, `BACKEND_PROTECTION_BYPASS`, `DATABASE_URL`, `BLOB_READ_WRITE_TOKEN`, `ALLOWED_ORIGINS` | both | unchanged | unchanged | none |

Optional, set only to change the default: web `AUTH_SESSION_RECHECK_SECONDS` (300, decision D8),
`AUTH_MAX_SESSION_HOURS` (12); api `PASSWORD_MIN_LENGTH` (15, D1), `LOCKOUT_THRESHOLD` (10),
`LOCKOUT_MINUTES` (15), `INVITE_TTL_HOURS` (72), `RESET_TTL_MINUTES` (30), `PWNED_PASSWORDS`
(`on`). `DEMO_USERS` is never set on the api project.

Real e-mail, once a sending domain is verified (SPF, DKIM, DMARC): api Production
`EMAIL_MODE=resend`, `RESEND_API_KEY` (Sensitive), `EMAIL_FROM` (an address on that domain),
redeploy the api, then "Forgot password?" sends a mail instead of only working through an admin.

## Running the account commands against a deployed database

The commands in the steps below run on your computer against the Neon database of one
environment. In a **new** terminal, from the repo root:

```bash
read -rs DATABASE_URL && export DATABASE_URL     # paste the Neon connection string, Enter (hidden)
export APP_BASE_URL=https://priorauth-web.vercel.app   # Preview: the web preview's branch URL
export EMAIL_MODE=off                                   # print links, send nothing
# ... the commands ...
exit                                                    # the variables go with the shell
```

- Connection string: Neon console → the project → **Branches** → the branch → **Connect**.
  Production = the main branch; a Preview deployment has its own branch, named after the Git
  branch (e.g. `preview/acc17-switch`). Check the branch name before pressing Enter.
- Variables set in the shell win over the repo's `.env`, so a local `DATABASE_URL` there is
  never used, as long as the export above succeeded.
- `APP_BASE_URL` matters: without it, `create-admin` prints a `http://localhost:3000` link.
- `import-demo-users` needs `DEMO_USERS` in the same shell: `read -rs DEMO_USERS && export
  DEMO_USERS`, then paste the list **without** the `\$` escapes that `frontend/.env.local` uses.
  The value Vercel holds may be marked Sensitive and not be readable; use the copy you made it
  from. The smoke-test account (`SMOKE_USER` on the mirror) must be in the list.
- The commands print usernames and one-time links, never a hash or password. Every change writes
  an audit row with actor `system:cli`. Send a link only to its owner.

If sign-in fails at any step: "Sign-in is not available" = the web cannot get an answer from
the API (key, bypass, database, redeploy: `docs/deploy/vercel.md`, section "Sign-in problems");
"Username or password is incorrect" = the API answered (wrong password, missing or locked account).

## 0 · Preconditions

- [ ] **P-41 is merged on origin** (PR #44: `frontend/vercel.json` preview pairing, protection
  bypass for the proxy **and** the sign-in calls, `smoke.yml`, `docs/deploy/vercel.md`).
  Without it a web preview calls `BACKEND_URL`,
  the **production** API and database, and step 2 would test against production.
- [ ] ACC-01 to ACC-16 merged on origin (done: #45–#60).
- [ ] You have: Vercel team access to both projects, the Neon console, the mirror repo
  `msebany/PriorAuth-Intelligence` (push), the `DEMO_USERS` list, a password manager.
- [ ] Tell the team the times of step 3b: everyone is signed out once and signs in again with
  the same username and password.

## 1 · Production catches up (sign-in unchanged)

The mirror's `main`, which Vercel deploys to Production, is still at `817a2b6` (before ACC-01).
Deploy the account code with `AUTH_SOURCE` unset in both projects, so sign-in stays as it is.

```bash
git fetch origin personal
git push personal origin/main:main     # a fast-forward; refuse anything else
```

Checks (Production):
- [ ] Both projects show a Ready production deployment for the new commit.
- [ ] `https://prior-auth-intelligence.vercel.app/health` answers.
- [ ] Sign in at `https://priorauth-web.vercel.app` with a `DEMO_USERS` account; the dashboard
  and a case open. The sign-in page shows the new text (ACC-12).
- [ ] The new tables exist: Neon console → main branch → Tables shows `users`, `auth_tokens`,
  `audit_events` (made by the API's first start).
- [ ] The smoke test passed (mirror → Actions → Smoke test (production)), if `smoke.yml` is on
  the mirror's `main`; otherwise run its checks by hand (health, sign-in, dashboard).

Back out: Instant Rollback of both projects to the previous deployment (see Rollback).

## 2 · Preview

Use one test branch so other previews are not affected, and set its variables **before** it
deploys (variables reach new deployments only).

1. Both projects → Settings → Environment Variables → add, environment **Preview**, branch
   `acc17-switch` (the Git branch field): web `AUTH_SOURCE`, web `AUTH_SECRET` (a new value from
   `npx auth secret`), api `AUTH_SOURCE`, api `APP_BASE_URL` (table above). Leave Production
   untouched.
2. Deploy the branch:
   ```bash
   git push personal origin/main:refs/heads/acc17-switch
   ```
   Both projects build a preview; the web preview calls the api preview of the same branch.
3. Seed that preview's database (section "Running the account commands", its Neon branch,
   `APP_BASE_URL` = the web preview URL):
   ```bash
   uv run python -m priorauth.accounts import-demo-users
   uv run python -m priorauth.accounts create-admin --username <admin> --display-name "<name>"
   ```
   If you redeploy the branch later and Neon makes a new database branch, seed again.

Checks (the web preview URL; Vercel asks for your Vercel login first):
- [ ] A `DEMO_USERS` account signs in with its old password; the sidebar has no Admin group (role reviewer).
- [ ] A wrong password gives "Username or password is incorrect. Check both and try again."
- [ ] The admin's set-password link (`…/invite#t=…`) opens, takes a 15-character password and
  signs in as admin; Admin → Users lists the imported reviewers.
- [ ] Admin invites a viewer, copies the link, sets the password in a private window: the
  viewer sees cases but no New case link and no Run, Chat or Approve actions.
- [ ] Admin → Audit shows `auth.login_succeeded`, `auth.login_failed`, `user.invited` and the
  `system:cli` rows from step 3.
- [ ] Admin disables the viewer: the viewer's next API call ends the session (D8).
- [ ] My account opens and "Sign out everywhere" works.
- [ ] Production is unaffected: sign in there still uses `DEMO_USERS`.

Clean up after the checks: delete branch `acc17-switch` on the mirror (its preview stops being
served) and remove its branch-scoped variables, or leave them for step 3's rehearsal.

## 3 · Production

Do 3a any time before; 3b and 3c minutes apart. Between 3b and 3c admin pages and My account
are refused (the API is still on demo); cases work.

**3a · Seed the production database** (main Neon branch, `APP_BASE_URL=https://priorauth-web.vercel.app`).
Harmless while both projects are on demo: nothing reads the users table yet.
```bash
uv run python -m priorauth.accounts import-demo-users
uv run python -m priorauth.accounts create-admin --username <admin> --display-name "<name>" [--email <address>]
```
- [ ] The import prints `imported: …; skipped: …` and every demo user is in one of the two; the admin link is saved
  in your password manager until you use it in 3c (valid 72 h).

**3b · Web.** web → Environment Variables → Production: add `AUTH_SOURCE=backend`; edit
`AUTH_SECRET` to a new value (Sensitive). Redeploy the web's production deployment.
- [ ] You were signed out; a `DEMO_USERS` account signs in with its old password.
- [ ] A case list and a case open (the API still treats everyone as a reviewer).

**3c · API.** api → Environment Variables → Production: add `AUTH_SOURCE=backend` and
`APP_BASE_URL`. Redeploy the api's production deployment.
- [ ] `/health` answers; the signed-in reviewer still sees cases (no 401).
- [ ] The admin link from 3a sets the password; Admin → Users and Admin → Audit open.
- [ ] Admin invites one test reviewer; the test reviewer signs in and opens a case.
- [ ] Audit shows the logins, the invite and the `system:cli` rows; no password, hash or token
  appears anywhere on the page.
- [ ] The smoke test passes (Actions → Smoke test (production) → Run workflow, or after the
  deployment). `SMOKE_USER` now signs in through the users table.
- [ ] Note the time and both deployment IDs below: the step 4 checklist starts now.

## Rollback

**Until step 4** (DEMO_USERS still in Vercel): api `AUTH_SOURCE` → `demo` (or delete it),
redeploy the api; **then** web `AUTH_SOURCE` → `demo`, redeploy the web. Keep the new
`AUTH_SECRET`. People sign in with `DEMO_USERS` again and are signed out once. The account tables
stay and do no harm.
- [ ] Check: a `DEMO_USERS` account signs in and opens a case.

**After step 4:** add `DEMO_USERS` back to the web first, then do the above.

**After the Part 2 PR is deployed** (no demo code left): Instant Rollback of the web, then the
api, to the deployment before it (Hobby: only the immediately previous one). A rollback turns
off automatic production deployments: after the fix is merged, production tile → Manage →
choose the new deployment → Confirm (`docs/deploy/vercel.md` section 4).

Account data is never rolled back by hand. If a database restore is needed, Neon can branch
from a point in time; restore only with a team decision (approvals name their reviewer).

## 4 · Checklist, then clean up

Decision B2 replaces the guide's "one stable week" with this checklist. Cleanup is the point of
no easy return (after it, rollback means redeploying old code), so every line below is done **in
Production**, after step 3c, before anything is deleted. It fits in one afternoon.

**4a · Checklist** (use the test reviewer from 3c for anything that changes an account):
- [ ] At least 2 hours since 3c, with no rollback and no 5xx on `/api/*` or the sign-in in the
  Logs of either project (Vercel → project → Logs, filter status 5xx).
- [ ] Every team member has signed in once with their old password (Admin → Users: nobody
  is missing; `import-demo-users` would have skipped no one by mistake).
- [ ] A full case as the test reviewer: upload → run → approve; the packet names them; Audit
  shows `case.created`, `case.run_started`, `case.decided`, `case.packet_downloaded`.
- [ ] Lockout and unlock: 10 wrong passwords for the test reviewer → the right one is refused
  too; Admin → Users → the test reviewer → Unlock → the right password works. Audit shows
  `auth.locked` and `user.unlocked`.
- [ ] Reset by an admin: Admin → Users → the test reviewer → reset link → set a new password
  in a private window → sign in. (`EMAIL_MODE` is off, so the admin copies the link.)
- [ ] Disable and enable: disable the test reviewer while they are signed in → their next
  action ends the session; enable → they sign in again.
- [ ] Sign out everywhere: signed in in two browsers, My account → Sign out everywhere → the
  other browser is signed out at its next action.
- [ ] One more production redeploy of the web (⋯ → Redeploy): people stay signed in (the
  `AUTH_SECRET` did not change) and the smoke test passes.
- [ ] Break-glass works from a terminal: `reset-link --username <test reviewer>` against the
  production database prints a link (section "Running the account commands"); do not use it.
- [ ] Delete the test reviewer (last): Admin → Users shows it as deleted, and the case it
  approved shows its name with "(account closed)".

If a line fails: fix it or roll back (section Rollback); cleanup waits until every line passes.

**4b · Clean up**
- [ ] web → Environment Variables: delete `DEMO_USERS` in Production, Preview **and**
  Development. Redeploy the web's production deployment.
- [ ] Sign-in still works (users table); the smoke test passes.
- [ ] Your local copies of the `DEMO_USERS` list are deleted.
- [ ] Vercel team overview lists only `priorauth-web` and `priorauth-api`: no Streamlit project
  (security review line 17).
- [ ] Tell Claude "the ACC-17 step 4 checklist passed in production" to start ACC-17 Part 2
  (removes `AUTH_SOURCE`, the demo sign-in code and `DEMO_USERS` from code and docs). Part 2 can
  be prepared before this and merged right after.

## 5 · After Part 2 is deployed

Part 2 (ACC-17) removed `AUTH_SOURCE`, the demo sign-in and `Settings.auth_source`; a leftover
variable is ignored, and `AUTH_SOURCE=demo` no longer brings the old sign-in back. Rollback to the
demo sign-in is then only by redeploying a deployment from before Part 2.

- [ ] Delete `AUTH_SOURCE` from both projects, all environments (the code no longer reads it).
- [ ] Delete the branch-scoped Preview variables of `acc17-switch` if any are left. Other
  previews now use the users table; their Neon branch is a copy of production, so its accounts
  can sign in there (Vercel login still required).

## Record (fill in; no values)

| Step | Date (UTC) | Deployment IDs (web / api) | Done by | Notes |
|---|---|---|---|---|
| 1 Production catches up | | | | |
| 2 Preview checks | | | | |
| 3 Production switch | | | | |
| 4a Checklist passed | | | | |
| 4b Clean up | | | | |
| 5 AUTH_SOURCE deleted | | | | |

These rows are the evidence for the open lines of `docs/security/accounts-review.md`: line 11
(`AUTH_SECRET` rotated, step 3b), line 16 (`DEMO_USERS` removed, step 4), line 17 (no Streamlit
deployment, step 4).
