# PriorAuth Intelligence (Capstone Project, Group 1)

PriorAuth Intelligence prepares prior-authorization packets for a lumbar spine MRI (CPT 72148)
under a fictional payer policy, CRHP-RAD-014. A clinic's documents go in: referral order,
insurance card, clinical note, therapy record. A team of agents reads them, checks each policy
criterion with a deterministic rules engine and drafts a cover letter in which every claim cites
a document line. A quality check rejects any claim it cannot trace to a line. A person then
reviews the result and approves, rejects or asks for changes. It is **administrative only**: it
does not diagnose, does not decide medical necessity and never submits anything to a payer. All
data is synthetic.

**Live app:** <https://priorauth-web.vercel.app> (accounts by invitation; ask an admin) ·
**API health:** <https://prior-auth-intelligence.vercel.app/health>

![Case review: each criterion with its status and cited lines; the cited line shown in its document](docs/images/review-screen.png)

## Architecture

![Deployment: the reviewer's browser uses the Next.js app on Vercel, which calls the FastAPI and LangGraph container on Vercel with an API key; the API keeps data in Neon Postgres and files in Vercel Blob, calls Gemini and sends masked traces to LangSmith](docs/images/architecture.png)

| Part | Technology | Where |
|---|---|---|
| Web app | Next.js 16, TypeScript, Tailwind v4, shadcn/ui, Auth.js | `frontend/`, Vercel project `priorauth-web` |
| API | FastAPI, server-sent events for run progress | `src/priorauth/api/`, Vercel container `priorauth-api` (`Dockerfile.vercel`) |
| Agents | LangGraph: coordinator, readiness and risk, packet and QA, reviewer answers | `src/priorauth/agents/` |
| Intake | Tesseract OCR, TF-IDF page classifier, labelled-line rules; Gemini only fills gaps, with a cited line | `src/priorauth/intake/` |
| Rules and risk | Deterministic rules for C1–C7; XGBoost return-risk score | `src/priorauth/rules/`, `risk/` |
| Data | Postgres (Neon): cases, accounts, audit log, graph checkpoints; Vercel Blob: documents, PDFs | `src/priorauth/storage/` |
| Tracing | LangSmith, prompts and answers masked | `src/priorauth/tracing.py` |

Four rules hold everywhere: a packet is saved only after a person approves it; criterion statuses
come from the rules engine, never from an LLM; document text is untrusted data and every LLM value
must cite a real line; nothing is ever sent to a payer. The interactive tour of the design is
[docs/architecture.html](docs/architecture.html) (open it in a browser).

## Quick start (Docker Compose)

Runs the API, Postgres 16 and the web app on your machine, the same shape as production. Needs
[Docker](https://docs.docker.com/get-docker/), Git and Node.js (only to make a random key in step 1).

```bash
git clone https://github.com/Aperion-AI-Cohort-02/Capstone-Project-Group-1-msebany.git
cd Capstone-Project-Group-1-msebany

# 1. The web app's cookie key (frontend/.env.local is git-ignored)
node -e "console.log('AUTH_SECRET=' + require('crypto').randomBytes(32).toString('base64url'))" > frontend/.env.local

# 2. Build and start everything (the first build takes a few minutes)
docker compose -f infra/docker-compose.yml up --build -d

# 3. Your first account, an admin; type a password of at least 15 characters, twice
docker compose -f infra/docker-compose.yml exec api python -m priorauth.accounts \
  create-admin --username <name> --display-name "<Your Name>" --password-prompt
```

Open <http://localhost:3000>, sign in, choose **New case → Use a sample case → case_001**. The
API docs are at <http://localhost:8080/docs>. Stop with
`docker compose -f infra/docker-compose.yml down` (add `-v` to delete the data).

Without more settings the stack runs on rules only: no Gemini, no LangSmith, and uploading your
own files is off (it needs a Vercel Blob token), so use the sample cases. To turn Gemini and
LangSmith on, put `GEMINI_API_KEY` and the `LANGSMITH_*` variables in a root `.env` (start from
`.env.example`); the API container reads it.

## Development setup

**Backend:** Python 3.12 and [uv](https://docs.astral.sh/uv/) (`winget install astral-sh.uv`,
or `curl -LsSf https://astral.sh/uv/install.sh | sh`), plus Tesseract for OCR
(`winget install UB-Mannheim.TesseractOCR`, `brew install tesseract` or
`apt-get install tesseract-ocr`).

```bash
uv sync --extra dev --extra data --extra agents --extra ml --extra server
cp .env.example .env            # optional: Gemini and LangSmith keys

# The API on SQLite, no Postgres needed (Git Bash, macOS or Linux shell)
export DATABASE_URL=sqlite:///.cache/priorauth.db PRIORAUTH_CHECKPOINTER=sqlite \
       BACKEND_API_KEY=local-dev-only-key
uv run python -m priorauth.accounts create-admin --username <name> --display-name "<Your Name>" --password-prompt
uv run uvicorn priorauth.api.main:app --reload --port 8080     # http://localhost:8080/docs
```

One case from the command line, with no API or database (it ends by asking for your decision):
`uv run python -m priorauth.run data/cases/case_001 --as-of 2026-12-01`.

**Frontend:** Node.js 22 or newer, in a second terminal.

```bash
cd frontend
npm ci
# frontend/.env.local needs AUTH_SECRET (as in the quick start, step 1), BACKEND_URL=http://localhost:8080
# and BACKEND_API_KEY=local-dev-only-key (the same key as the API)
npm run dev                     # http://localhost:3000
```

More detail: [docs/development.md](docs/development.md) (extras, checkpoints, the Docker image,
accounts and email settings, code layout, the cases, intake, policy search) and
[frontend/README.md](frontend/README.md) (every frontend variable, sign-in, scripts, e2e tests).

## Tests

```bash
uv run pytest -q                                                    # backend, offline
uv run ruff check src tests && uv run ruff format --check src tests
cd frontend && npm run lint && npm run typecheck && npm test        # frontend
```

Tests never call Gemini or LangSmith (`PRIORAUTH_OFFLINE=1`). CI runs the same checks on every
pull request (`.github/workflows/ci.yml`: jobs backend, frontend, docker), plus Playwright
end-to-end tests (`npm run test:e2e`, `npm run test:e2e:accounts`; see frontend/README.md).

Evaluation on the 15 development cases (rules only, offline):
`uv run python -m priorauth.evaluation.e2e_eval --split dev --intake rules --out reports`.
The held-out test split was run once for the final report; do not run it again.

## Results

On the 25 held-out test cases the system meets its targets for key-field extraction (91.8%; 94.5%
with Gemini), page types (98.9%), criterion accuracy (92.6%; 94.3%), missing documents (100%),
letter citations (100%), seeded false claims caught (125 / 125), packets saved without approval
(0) and prompt injections resisted (3 / 3). It misses two: route accuracy is 76% (target 90%)
and policy recall@3 is 81% (target 85%). Every route miss starts on a scanned page that OCR reads
badly. Full report, error analysis and limitations: [docs/evaluation.md](docs/evaluation.md).

## Deployment

Both parts run on Vercel (Hobby): the web app as a Next.js project (`frontend/`), the API as a
container (`Dockerfile.vercel`), with Neon Postgres and Vercel Blob. Vercel Hobby cannot connect
to an organization's repository, so it deploys from the public mirror
`msebany/PriorAuth-Intelligence`. Work and pull requests happen on the class repository; after a
merge, pushing `main` to the mirror deploys production, and a smoke test checks it. A branch
pushed to the mirror gets a preview of both parts, paired with each other. Setup and settings:
[docs/deploy/vercel.md](docs/deploy/vercel.md). Rollback, key rotation, logs and incidents:
[docs/runbook.md](docs/runbook.md).

## Documentation

| Document | For |
|---|---|
| [docs/user-guide.md](docs/user-guide.md) | Reviewers and admins: using the app, with screenshots |
| [docs/evaluation.md](docs/evaluation.md) | Final evaluation: setup, results, baselines, errors, safety, cost, limitations |
| [docs/architecture.html](docs/architecture.html) | Interactive architecture tour and project status |
| [docs/development.md](docs/development.md) | Developer reference behind this README |
| [docs/deploy/vercel.md](docs/deploy/vercel.md) | Vercel projects, settings and previews |
| [docs/runbook.md](docs/runbook.md) | Operations: deploy, rollback, keys, logs, traces, incidents |
| [docs/runbooks/accounts.md](docs/runbooks/accounts.md) | Accounts: invite, unlock, break-glass |
| [docs/decisions/](docs/decisions/) | Decision records |
| [docs/demo-script.md](docs/demo-script.md) | The 3-minute demo |
| API reference | `/docs` on a running API (OpenAPI), e.g. <http://localhost:8080/docs> |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branches, pull requests, Definition of Done, Claude Code rules |
| [docs/proposal.docx](docs/proposal.docx) | The original project proposal |

## Team

The team uses owner numbers, not names.

| Owner | Area |
|---|---|
| #1 | Platform lead: shared schemas, CI/CD, repository structure, code quality, LangSmith datasets, evaluation and its report |
| #2 | Intake and storage: case generator, OCR, page classifier, extraction, uploads and file storage, backend Docker image, accounts |
| #3 | Intelligence and tracing: policy search, rules, return-risk model, LangSmith tracing, reviewer chat, permissions |
| #4 | Product lead: agents, FastAPI service, checkpoints, frontend (design system, review screens), Vercel deployment |

## Data and license

All data is synthetic. Cedar Ridge Health Plan, policy CRHP-RAD-014 and every patient, provider
and clinic in `data/cases/` are made up (names from Faker); never upload real patient documents.
Each case's `gold.json` answer key is for evaluation only and is never read by the product.

The repository has no open-source license: it is coursework, and all rights stay with the
authors. Third-party packages keep their own licenses (`pyproject.toml`, `frontend/package.json`).
