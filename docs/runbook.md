# Runbook

What to do when something goes wrong with the deployed PriorAuth Intelligence, and how to do the
routine operations (deploy, roll back, rotate a key). Each problem is laid out as **symptom →
check → fix**.

- **Setup** (the two Vercel projects, Neon, Blob, protection bypass, every variable):
  [docs/deploy/vercel.md](deploy/vercel.md).
- **Switching sign-in to reviewer accounts:**
  [docs/runbooks/accounts-switch.md](runbooks/accounts-switch.md).

This page names variables, never their values. Secret values go straight from where they are
made (a password manager, `node -e "console.log(require('crypto').randomBytes(32).toString('base64url'))"`, a provider's dashboard) into the Vercel dashboard.
They never go into a file in the repo, a chat, a ticket or a log.

## Where things are

| What | Where |
|---|---|
| Frontend (Next.js) | Vercel project `priorauth-web`, production domain `https://priorauth-web.vercel.app` |
| Backend (FastAPI container) | Vercel project `priorauth-api`, production domain `https://prior-auth-intelligence.vercel.app` |
| Source that Vercel deploys | Mirror repo `msebany/PriorAuth-Intelligence`: its `main` is production, other branches are previews. Work and PRs happen on the class repo (origin). |
| Database | Neon Postgres (Vercel Marketplace). Production has its own branch; each preview gets a database branch of its own. |
| Uploaded documents, packet PDFs | Vercel Blob (private), shared by Production and Preview. Paths: `cases/<case_id>/documents/…` and `runs/<case_id>/…` |
| Traces | LangSmith projects `priorauth-prod` (production) and `priorauth-preview` |
| Logs | Vercel → project → **Logs** (and **Observability**) |
| Smoke test | Mirror repo → Actions → **Smoke test (production)**. It runs after every production deploy. |
| CI | Origin's Actions are blocked by organization billing (since 2026-12-18). Push the branch to the mirror and read that run instead. |

`web` means `priorauth-web` and `api` means `priorauth-api` below. Changes to a Vercel variable
reach only **new** deployments: after editing one, go to Deployments → the newest deployment of
that environment → ⋯ → **Redeploy**.

---

## 1 · Deploy

**When:** a PR is merged on origin and should go live.

1. **Check:** the PR's CI passed. That means the mirror run, while origin's Actions are blocked.
2. **Deploy:** push origin's `main` to the mirror's `main`:
   ```bash
   git fetch origin
   git push personal origin/main:main
   ```
   Vercel builds both projects. A change that only touches `frontend/` still rebuilds both.
3. **Check:**
   - Vercel → each project → Deployments: the newest production deployment is **Ready** and holds
     the production domain.
   - `https://prior-auth-intelligence.vercel.app/health` returns `"status": "ok"`.
   - The **Smoke test (production)** run on the mirror is green.
4. **Fix if not:**
   - Build failed: open the deployment → **Building** log. Fix it on a new PR; production keeps
     the previous deployment.
   - Smoke test red: see the matching section below (sign-in, API down, cold start). If it can't
     be fixed quickly, roll back (section 2).

If a rollback happened earlier, new merges build but do **not** go live (section 2, step 3).

## 2 · Roll back

**Symptom:** a production deploy broke something (smoke test red, errors in Logs, users report
it).

1. **Check** which project is broken: web pages fail, or the API (`/health` or `/api/...` calls)
   fails. Roll back only the broken one, unless the change spanned both. If the API contract
   changed, roll back both.
2. **Fix (code):** Vercel → project → **Deployments** → the previous production deployment → ⋯ →
   **Instant Rollback**. On Hobby, only the immediately previous production deployment can be
   restored.
   - **Check:** the production domain now serves that deployment (its tile shows the domain),
     `/health` is ok, and the smoke test passes when run by hand (mirror → Actions → Smoke test →
     Run workflow).
3. **After the fix:** a rollback **turns off automatic production domain assignment**. Merge the
   fix (section 1), then: production tile → **Manage** → choose the new deployment → **Confirm**
   (or `vercel promote <deployment-url>`). Until then, new merges stay previews.
4. **Fix (data), only if data was damaged:** Neon console → project → **Branches** → **Restore**
   the production branch to a time before the damage, or create a branch from that time and
   point `DATABASE_URL` (api, Production) at it, then redeploy the api.
   - **Check:** the dashboard lists the cases you expect.
   - Schema changes are kept backwards compatible for one release, so rolling back the code alone
     does not need a database restore.

Rollback drill log (P-61 "Done when"):

| Date | Project | From → to deployment | Promoted back by | Done by |
|---|---|---|---|---|
| | | | | |

## 3 · Rotate a key

**When:** a key leaked (committed, pasted, shown in a screenshot), a teammate leaves, or as
practice.

General order: **make the new value → put it everywhere it is used → redeploy → check → revoke the
old value.** Rotating in that order keeps the downtime to the redeploy.

| Secret | Used by | Make a new one | Effect of rotating |
|---|---|---|---|
| `BACKEND_API_KEY` | web **and** api (the same value in both, per environment) | `openssl rand -hex 32` or a password manager | Between the two redeploys every API call gets 401 `invalid_api_key` ("Sign-in is not available"). Redeploy both back to back. |
| `AUTH_SECRET` | web | `node -e "console.log(require('crypto').randomBytes(32).toString('base64url'))"` | Everyone is signed out once. |
| `GEMINI_API_KEY` | api | Google AI Studio → API keys → create, then delete the old one | None. Without a key, LLM steps fall back to rules and templates. |
| `LANGSMITH_API_KEY` | api | LangSmith → Settings → API keys | Traces stop until redeployed; the app itself is unaffected. |
| `BLOB_READ_WRITE_TOKEN` | web and api | Vercel → Storage → the Blob store → reconnect / new token | Uploads and packet downloads fail until both are redeployed. |
| `DATABASE_URL` (password) | api | Neon console → Roles → reset password. The Vercel integration updates the variable; check it did. | API calls fail until redeployed. |
| `BACKEND_PROTECTION_BYPASS` | web (Preview only), matches api's Protection Bypass for Automation | api → Settings → Deployment Protection → regenerate | Previews only. |
| `RESEND_API_KEY` | api (if `EMAIL_MODE=resend`) | Resend dashboard | Invite and reset emails fail until redeployed. |
| `SMOKE_PASSWORD` | mirror Actions secret | Reset the smoke reviewer's password in the app (Admin → Users), then update the secret | Smoke test fails until updated. |

**Worked example: rotating `BACKEND_API_KEY` in Production**

1. Make a new value and keep it only in a password manager.
2. Vercel → `priorauth-api` → Settings → Environment Variables → `BACKEND_API_KEY` (Production) →
   Edit → paste → Save. Do the same in `priorauth-web`.
3. Redeploy `priorauth-api` (Production), then `priorauth-web` (Production), straight after
   each other.
4. **Check:**
   - Sign in on `https://priorauth-web.vercel.app` and open the dashboard.
   - `curl -s -o /dev/null -w "%{http_code}\n" -H "X-API-Key: <old value>" https://prior-auth-intelligence.vercel.app/cases`
     prints `401`.
   - The smoke test passes when run by hand.
5. Do the same for Preview if that value leaked too (Preview has its own value).

Key rotation log:

| Date | Secret | Environment | Done by | Checked by |
|---|---|---|---|---|
| | | | | |

## 4 · Read logs

**Symptom:** an error on a screen, a red smoke test, a 500 or 504.

1. **Check:** Vercel → `priorauth-api` → **Logs**. Filter by environment (Production), by status
   code (5xx) and by time.
   - In production and preview the API writes **one JSON object per line** (`priorauth/logs.py`):
     ```json
     {"time": "2026-12-18T19:02:11.481+00:00", "level": "INFO", "logger": "priorauth.api.routes.runs",
      "message": "run step_finished intake_documents", "case_id": "case_3f9a1c20b7de",
      "run_id": "…", "trace_id": "…", "request_id": "9c1e0f2a4b6d"}
     ```
   - `case_id` appears on every line of a case's request and run. `run_id`/`trace_id` (the same
     value: the LangSmith trace id) appear on every line written during a graph run, including
     lines from inside its steps. `request_id` ties together the lines of one API request.
   - **Find everything about one case:** paste its id (from the URL `/cases/<case_id>`) into the
     Logs search box. A normal run writes `run run_started`, one `run step_finished <step>` line
     per step, then `run awaiting_approval` or `run finished`. A failure writes `run failed for …`
     with the error type.
   - Errors give the error type and a traceback (`error`, `traceback`), never the error's message
     text when that could quote a document.
   - Locally the same lines are readable text, with the ids in brackets. To get JSON locally,
     set `PRIORAUTH_LOG_FORMAT=json` (`auto` = JSON in production and preview; `text` forces text).
2. **Observability** tab: error rate, durations and 504s (time limit reached) per route.
3. Logs carry ids, step names, counts and error types only. Document text and names never appear
   in logs (`tests/api/test_logs_api.py` checks a full run). If you ever see any, treat it as a bug.
4. **Fix:** from the error, go to the section below that matches it. To see the steps themselves,
   open the trace (section 5) with the line's `trace_id`.

## 4a · Cost and quality dashboard (LangSmith)

Shows tokens per case, latency p50/p95 and error rate for production runs.

**Open it:** LangSmith → **Monitoring** (or **Dashboards**) → **PriorAuth production**.

**Create it once.** Menu names can differ slightly between LangSmith versions.

1. LangSmith → **Monitoring / Dashboards** → **+ New dashboard**, named `PriorAuth production`.
2. Add the charts below. For each one:
   - set **Project** to `priorauth-prod`
   - filter to root runs named `prepare_case` (one per case run)
   - group by day

   | Chart | Metric |
   |---|---|
   | Tokens per case | Total tokens, aggregated as an **average per trace**. Add a second series with the total per day for the budget. |
   | Latency | Trace latency **P50** and **P95**. If the chart offers only P50/P99, use those and note it in the title. |
   | Error rate | Trace **error rate** (share of runs with an error). |
   | Runs | Trace count, to read the other charts against. |
   | Gemini calls (optional) | Run name `gemini.generate_content`: count and error rate. Quota errors show here first (section 7). |
3. Save. Every project also has a built-in monitoring page (the project → **Monitor** tab) with
   trace count, latency, errors and tokens; it is a quick check when the dashboard is not set up.

**Read it:**
- Tokens per case rising means longer letters or more Gemini retries. Each run stops at
  `PRIORAUTH_TOKEN_BUDGET` (section 7).
- p95 latency near the API's time limit means 504s are coming (section 6).
- A jump in errors: open one failed trace and match its `trace_id` in the Vercel logs (section 4).

## 5 · Find a trace by case_id

**When:** a case behaved oddly and you want to see each step.

1. **Check:** LangSmith → project `priorauth-prod` (`priorauth-preview` for previews) → Runs.
2. Filter: **Metadata** `case_id` = the case id from the URL (`/cases/<case_id>`). The root run is
   named `prepare_case`. Its children are the graph steps (intake, rules, policy, draft, QA)
   with Gemini calls inside.
3. The run id of each graph run is also stored in the database table `runs` (`run_id` = LangSmith
   trace id). Approval and reviewer feedback are attached to that trace.
4. Inputs and outputs are masked: you see fact names, statuses, clause ids and token counts, not
   document text.

## 6 · Cold starts and slow first requests

**Symptom:** the first request after a quiet period takes 10–30 s, or the first sign-in after a
pause says "Sign-in is not available" and then works on retry.

1. **Check:**
   - `curl -s -w "\n%{time_total}s\n" https://prior-auth-intelligence.vercel.app/health`: slow
     once, fast after.
   - In Logs, the slow request is the first after an idle gap.
2. **Why:** the API container scales to zero (Production after 5 minutes idle, previews after
   30 s). Neon also suspends an idle database and wakes it on the next query.
3. **Fix:** nothing is broken. Before a demo, open `/health` and the dashboard once to warm both
   up. If cold starts make requests hit the time limit (504), check Settings → Functions →
   Advanced → **Default Max Duration** on `priorauth-api`.

## 7 · Gemini quota or key errors

**Symptom:** cover letters look like the plain template, "Ask a question" answers are missing or
generic, or an intake run with `--llm` finds fewer facts. The app keeps working: every Gemini
call falls back to the rule-based path.

1. **Check:**
   - api Logs show `429` / `RESOURCE_EXHAUSTED` (quota) or `API key not valid` (key).
   - `/health` → `checks.gemini_key` is `false` when no key is set.
   - LangSmith: `gemini.generate_content` runs with errors.
   - Google AI Studio → usage for the key.
2. **Fix:**
   - Quota: wait for the daily reset, or switch to a model with spare quota with
     `PRIORAUTH_GEMINI_MODEL` (api), then redeploy.
   - Key: rotate it (section 3).
   - A single run using too many tokens is stopped by the run guard `PRIORAUTH_TOKEN_BUDGET`
     (default 200,000 tokens per run). Lower it to protect the quota.

## 8 · Database full

**Symptom:** creating a case, starting a run or approving fails with a 500. api Logs show
Postgres errors such as "could not extend file" or a Neon storage limit message. `/health` may
say `degraded` (`checks.database: false`).

1. **Check:** Neon console → project → **Monitoring / Storage**. The free plan holds 0.5 GB per
   project. LangGraph checkpoints (`checkpoints`, `checkpoint_writes`, `checkpoint_blobs`) grow
   fastest.
2. **Fix:**
   - Delete old demo cases (section 10), or delete old preview database branches (Neon →
     Branches). Each preview has one, and they count against the project.
   - Then check that `/health` is `ok` again.

## 9 · Blob storage full

**Symptom:** uploads on the New case screen fail, or packet PDFs fail to save. Logs show Blob
errors (quota or 403).

1. **Check:** Vercel → Storage → the Blob store → usage. The free tier is 1 GB and 10,000 simple
   operations a month. Previews share this store with Production.
2. **Fix:** delete documents and packets of old demo cases (section 10, Blob step). If the monthly
   operation count is the problem, wait for the month to reset and avoid running the full smoke
   flow repeatedly (it uploads files).

## 10 · Delete a case (data location and deletion)

All data is synthetic, but cases are deleted as if they were real. There is no delete button or
endpoint yet, so deletion is done by hand, by someone with database and Blob access.

1. **Blob** (Vercel → Storage → the Blob store → Browser): delete the folders
   `cases/<case_id>/documents/` and `runs/<case_id>/`.
2. **Database** (Neon → SQL Editor, production branch), in one transaction:
   ```sql
   BEGIN;
   DELETE FROM document_text WHERE document_id IN (SELECT id FROM documents WHERE case_id = :case_id);
   DELETE FROM documents  WHERE case_id = :case_id;
   DELETE FROM steps      WHERE case_id = :case_id;
   DELETE FROM packets    WHERE case_id = :case_id;
   DELETE FROM approvals  WHERE case_id = :case_id;
   DELETE FROM chat       WHERE case_id = :case_id;
   DELETE FROM runs       WHERE case_id = :case_id;
   DELETE FROM checkpoint_writes WHERE thread_id = :case_id;
   DELETE FROM checkpoint_blobs  WHERE thread_id = :case_id;
   DELETE FROM checkpoints       WHERE thread_id = :case_id;
   DELETE FROM cases      WHERE case_id = :case_id;
   COMMIT;
   ```
   Replace `:case_id` with the quoted case id. `audit_events` is append-only and keeps its rows:
   they hold ids and actions, not document content.
3. **LangSmith:** traces are masked (no document text). To remove them anyway, filter by
   metadata `case_id` (section 5) and delete the runs.
4. **Check:** the case is gone from the dashboard, and `/cases/<case_id>` returns 404.

## 11 · Vercel Hobby usage limits

**Symptom:** Vercel e-mails about usage, deployments pause, or the API stops answering late in the
month.

1. **Check:** Vercel → team → **Usage**. On Hobby the container runtime has **4 Active-CPU hours a
   month**. Each run uses CPU for OCR and the graph, so check weekly, more often before a demo.
   Also watch build minutes and Blob operations.
2. **Fix:**
   - Stop non-essential use: don't run the full smoke flow or bulk evaluation against production.
     Evaluations run locally.
   - Delete stale preview deployments.
   - If the hours run out before a deadline, move the API to Cloud Run (section 12).

## 12 · Fallback: move the API to Google Cloud Run

**When:** the Vercel container runtime is blocked (beta problems, memory, time limit, used-up
hours). This needs a Google Cloud account with billing (the free tier still asks for a card).
Set a budget alert.

1. Build the same image (`Dockerfile.vercel`; the repo has no plain `Dockerfile`, so
   `gcloud run deploy --source .` would not build it), push it to Artifact Registry and deploy it:
   ```bash
   IMAGE=europe-west1-docker.pkg.dev/<gcp-project>/priorauth/api:$(git rev-parse --short HEAD)
   gcloud artifacts repositories create priorauth --repository-format=docker --location=europe-west1  # once
   gcloud auth configure-docker europe-west1-docker.pkg.dev                                            # once
   docker build -f Dockerfile.vercel -t "$IMAGE" . && docker push "$IMAGE"
   gcloud run deploy priorauth-api --image "$IMAGE" --region europe-west1 --allow-unauthenticated \
     --memory 2Gi --timeout 900 --min-instances 0 --max-instances 2 --port 8080 \
     --set-env-vars PRIORAUTH_ENV=production,LANGSMITH_TRACING=true,LANGSMITH_PROJECT=priorauth-prod \
     --set-secrets GEMINI_API_KEY=gemini-key:latest,LANGSMITH_API_KEY=langsmith-key:latest,BACKEND_API_KEY=backend-api-key:latest,DATABASE_URL=database-url:latest,BLOB_READ_WRITE_TOKEN=blob-token:latest
   ```
   - Create the secrets in Secret Manager first, with the same values as the Vercel api project.
   - `--allow-unauthenticated` is safe: every API route except `/health` (and the `/docs` pages) needs the `X-API-Key`.
   - Set `ALLOWED_ORIGINS` and the other api variables from
     [docs/deploy/vercel.md](deploy/vercel.md) with `--set-env-vars` too.
2. Set `BACKEND_URL` in `priorauth-web` (Production) to the Cloud Run URL and redeploy the web.
3. **Check:**
   - `<cloud-run-url>/health` is `ok`.
   - Signing in and opening the dashboard on `https://priorauth-web.vercel.app` works.
   - Run the smoke test by hand. Its `PROD_API_URL` variable still points at Vercel, so update it
     or expect the `/health` step to check the old API.
4. **Going back:** point `BACKEND_URL` at the Vercel API again and redeploy the web. Scale the Cloud
   Run service to zero or delete it.
