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

| Variable          | Purpose                                                                                                                                                                      |
| ----------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `AUTH_SECRET`     | Auth.js cookie encryption key. Generate with `npx auth secret`.                                                                                                              |
| `DEMO_USERS`      | Demo reviewers as `username:bcrypt-hash` pairs, comma separated. Hash a password with `node -e "console.log(require('bcryptjs').hashSync(process.argv[1], 12))" 'password'`. |
| `BACKEND_URL`     | FastAPI backend, e.g. `http://localhost:8080` (used by the `/api` proxy, P-31).                                                                                              |
| `BACKEND_API_KEY` | Sent to the backend as `X-API-Key` by the proxy (P-31).                                                                                                                      |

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

After changing a backend response model: `npm run gen:openapi && npm run gen:api`, then commit
both files.
