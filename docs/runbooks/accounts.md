# Runbook: reviewer accounts (ACC-18)

Day-to-day account work for admins and for whoever holds database access. Each task says
**where**, **steps** and **check**. Every change below writes a row to the audit log
(Admin → Audit log); the command line writes it with actor `system:cli`.

- How the screens work, for every user: [../user-guide.md](../user-guide.md).
- Roles, commands and backend variables: the root [README](../../README.md), "Accounts".
- Deploying, rolling back and every other key: [../runbook.md](../runbook.md).

Rules for everything here:

- An invite or reset link is a password in all but name. Send it only to its owner, over a
  channel only they read. Never paste it in a ticket, chat channel or screenshot.
- Nobody, admin included, ever sees or sets another person's password.
- Run the command line against a hosted database only from a fresh terminal with the connection
  string in a shell variable (below), never in a file in the repo.

## Running the command line against a deployed database

From the repo root, in a **new** terminal:

```bash
read -rs DATABASE_URL && export DATABASE_URL           # paste the connection string, Enter (hidden)
export APP_BASE_URL=https://priorauth-web.vercel.app   # the web app the link must open
export EMAIL_MODE=off                                   # print links, send nothing
uv run python -m priorauth.accounts <command> ...
exit                                                    # the variables go with the shell
```

Connection string: Neon console → the project → **Branches** → the branch → **Connect**
(Production = the main branch; each Preview has its own branch). Check the branch before
pressing Enter. Without `APP_BASE_URL` the printed link points at `http://localhost:3000`.
Exit codes: 0 done, 1 refused (e.g. unknown username), 2 not configured (no `DATABASE_URL`).

## 1 · Invite a person

**Where:** Admin → Users → **Invite user** (admins only).

1. Fill in display name, username (permanent, never reused), email and role.
2. **Send invite**. The dialog shows the one-time link once, with **Copy**, and says whether the
   email was sent (`EMAIL_MODE=resend`) or not (`off`).
3. If it was not sent, copy the link and give it to the person yourself.
4. They open it, choose a password and sign in. The link works once, for `INVITE_TTL_HOURS`
   (72 h).

**Link lost or expired:** open the user (status *Invited*) → **New invite link** (or the row's ⋯ menu). Earlier
links stop working.

**Check:** the user's status changes from *Invited* to *Active* after they accept; the audit log
shows `user.invited`, then `user.invite_accepted`.

The very first admin of a new database cannot be invited from the screen: use `create-admin`
(README, "Accounts").

## 2 · Unlock an account

An account locks for `LOCKOUT_MINUTES` (15) after `LOCKOUT_THRESHOLD` (10) wrong passwords in a
row. The person only sees "Username or password is incorrect" (the sign-in page never says an
account is locked). Waiting out the lock also works.

**Where:** Admin → Users → the person → **Unlock** → confirm.

**Check:** the *Locked* chip is gone; audit `user.unlocked`. If the lock comes back at once,
someone is guessing the password: look at `auth.login_failed` rows for that account
(Admin → Audit log, Target = the username) before unlocking again, and consider **Send password
reset link** instead.

## 3 · Forgotten password

1. The person uses **Forgot password?** on the sign-in page. If their account has an email,
   they get a link that works once for 30 minutes.
2. No email on the account, or it does not arrive: Admin → Users → the person → **Send password
   reset link**. The dialog shows the link once when email is off; pass it on as in section 1.

A reset signs the person out on every device. Audit: `auth.password_reset_requested`, then
`auth.password_reset_completed`.

## 4 · Someone leaves, or must lose access now

- **Disable** (Admin → Users → the person → **Disable**): signed out everywhere at their next
  click, cannot sign in, can be enabled again. Use this first.
- **Delete** (**Delete account…**, type the username to confirm): final. The username stays reserved,
  the password hash and email are erased, approvals they made stay and show as
  "username (account closed)".
- **Sign out everywhere** ends every session but keeps the account active (e.g. a lost laptop,
  followed by a reset link).

You cannot disable, delete or demote yourself, or the last active admin: make another admin
first.

## 5 · Break-glass: no admin can sign in

Use when every admin is locked out, has forgotten the password, or the only admin left. Needs
database access, so only the people who hold the Neon credentials can do it.

```bash
# in the fresh terminal from "Running the command line ..." above
uv run python -m priorauth.accounts unlock --username <admin>       # clears the lock at once
uv run python -m priorauth.accounts reset-link --username <admin>   # prints a reset link, 30 min
```

- `unlock` is enough when the password is known and the account is only locked.
- `reset-link` works only for an *active* account. It prints a link; nothing is emailed. Give it
  to that admin and close the terminal.
- No active admin left at all (every admin disabled or deleted): create a new one with
  `create-admin --username <new-name> --display-name "<name>"` (a deleted username cannot be
  used again), then that admin enables the disabled accounts or invites new ones.

**Check:** the admin signs in; Admin → Audit log shows `user.unlocked` or
`auth.password_reset_requested` with actor `system:cli`. Tell the team break-glass was used,
and why; the audit row is the record.

## 6 · Rotate `BACKEND_API_KEY` or `AUTH_SECRET`

Do it when a value leaked (committed, pasted, in a screenshot), when someone with access leaves,
or as practice. Steps for every key, and a worked example for `BACKEND_API_KEY`:
[../runbook.md](../runbook.md), section 3. Always: new value → set it everywhere → redeploy →
check → forget the old value. Each environment (Preview, Production) has its own values.

What users notice:

| Secret | Where | What users notice | Tell them |
|---|---|---|---|
| `BACKEND_API_KEY` | the same value in `priorauth-api` **and** `priorauth-web` | Between the two redeploys, sign-in says "Sign-in is not available" and signed-in pages fail to load. Nobody is signed out: once both are redeployed, a reload works. Redeploy the two back to back. | "The app may show errors for a minute; reload after that." |
| `AUTH_SECRET` | `priorauth-web` only | Everyone is signed out once (old session cookies no longer decrypt) and must sign in again. Unsaved typing in a form is lost; cases, runs and approvals are not (a run continues from its checkpoint when the case is reopened). | "You will be asked to sign in again." |

**Check after `AUTH_SECRET`:** a browser that was signed in lands on the sign-in page; signing in
works. **After `BACKEND_API_KEY`:** sign in and open the dashboard, and a call with the old key
gets 401 (the curl line in runbook section 3).

Rotating `AUTH_SECRET` does not end anyone's access by itself if they know their password. To
shut one person out, disable them (section 4); to end every session of one account, use **Sign
out everywhere**.

## Rotation and break-glass log

Fill in; never a value.

| Date | What | Environment | Done by | Reason |
|---|---|---|---|---|
| | | | | |
