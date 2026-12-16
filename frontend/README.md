# PriorAuth Intelligence: web app

Next.js (App Router) front end for the reviewer. Administrative support only; synthetic data only.
Rules for this folder: [CLAUDE.md](CLAUDE.md). Design tokens: [app/globals.css](app/globals.css).

## Run locally

```bash
npm ci
npm run dev   # http://localhost:3000 (sign in with a DEMO_USERS account)
```

Set these in `frontend/.env.local` (git-ignored). All are server-only: never prefix them with
`NEXT_PUBLIC_`.

| Variable                | Purpose                                                                                                                                                                      |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AUTH_SECRET`           | Auth.js cookie encryption key. Generate with `npx auth secret`.                                                                                                              |
| `DEMO_USERS`            | Demo reviewers as `username:bcrypt-hash` pairs, comma separated. Hash a password with `node -e "console.log(require('bcryptjs').hashSync(process.argv[1], 12))" 'password'`. |
| `BACKEND_URL`           | FastAPI backend, e.g. `http://localhost:8080` (used by the `/api` proxy).                                                                                                    |
| `BACKEND_API_KEY`       | Sent to the backend as `X-API-Key` by the proxy.                                                                                                                             |
| `BLOB_READ_WRITE_TOKEN` | Vercel Blob store token; `/api/uploads` uses it to issue short-lived client-upload tokens.                                                                                   |

## Scripts

| Script                            | What it does                                                                     |
| --------------------------------- | -------------------------------------------------------------------------------- |
| `npm run dev` / `build` / `start` | Next.js dev server, production build, production server                          |
| `npm run lint`                    | ESLint (Next.js core-web-vitals + TypeScript rules)                              |
| `npm run typecheck`               | `next typegen` + `tsc --noEmit` (strict)                                         |
| `npm test`                        | Vitest + Testing Library (jsdom)                                                 |
| `npm run test:e2e`                | Playwright (`npx playwright install chromium` once)                              |
| `npm run format` / `format:check` | Prettier with the Tailwind class-sorting plugin                                  |
| `npm run gen:openapi`             | Export the backend's OpenAPI to `openapi.json` (needs `uv` and the backend venv) |
| `npm run gen:api`                 | Generate `lib/api/schema.d.ts` from `openapi.json` (openapi-typescript)          |
| `npm run gen:api:check`           | Fail if `lib/api/schema.d.ts` does not match `openapi.json` (CI)                 |
| `npm run test:bundle`             | After a build: fail if a server secret is in `.next/static` or prerendered pages |

After changing a backend response model: `npm run gen:openapi && npm run gen:api`, then commit
both files.

## Talking to the backend

The browser never calls the backend. Everything goes through the Next.js server:

- `lib/api/client.ts`: openapi-fetch client typed from `schema.d.ts`, base URL `/api`.
- `app/api/[...path]/route.ts`: GET/POST proxy to `BACKEND_URL`. Needs a session (401 JSON
  otherwise), adds `X-API-Key` and `X-Reviewer` (the login name), drops any such headers sent by
  the browser, and streams the response back unbuffered (Server-Sent Events for runs).
- `app/api/uploads/route.ts`: Vercel Blob client-upload tokens for signed-in users (PDF, DOCX,
  PNG, JPEG; 10 MB; limits in `lib/uploads.ts`). The backend checks every file again.
- `hooks/use-cases.ts`: TanStack Query hooks `useCases`, `useCase`, `useApprove`, and
  `useStartRun` (reads the run's SSE events). `QueryProvider` wraps the signed-in pages.

Bundle secret check, as CI runs it (throwaway values, never real ones):

```bash
export BACKEND_API_KEY=bundle-sentinel-0123456789 BACKEND_URL=http://backend.invalid
npm run build && npm run test:bundle
```
