# Frontend rules

The Next.js app is not scaffolded yet; these rules apply from the first commit that creates it.

Stack: Next.js (App Router) + React + TypeScript (strict) + Tailwind CSS v4 + shadcn/ui +
TanStack Query + openapi-fetch + React Hook Form + Zod + lucide-react. Use the frontend-design skill.

## Design system
- Colors only from theme tokens in app/globals.css (primary teal, success, warning, info,
  destructive). Never hard-code hex colors in components.
- Font Inter; text sizes 12/14/16/20/24/30; 4px spacing scale; radius 8px; subtle borders.
- Status = color + icon + text (Met, Not met, Unknown, Exception applies). Never color alone.
- Light and dark mode must both work.

## UX rules
- Every data view has loading (Skeleton), empty and error (message + how to fix + Retry) states.
- Confirm approve/reject in a Dialog. Notes required for reject/request changes.
- Show the disclaimer "Administrative support only. ..." on review and packet pages.
- Accessibility: WCAG 2.1 AA contrast, visible focus, keyboard reachable, labels, aria-live for progress.
- Responsive: 1280px design; at 768px sidebar collapses and columns stack.

## Code rules
- Components in components/features (PascalCase.tsx); shadcn primitives in components/ui.
- API access only through lib/api/client.ts (typed from schema.d.ts; regenerate with npm run gen:api).
- The browser calls only /api/ route handlers. Secrets and BACKEND_URL are server-only.
  Never use NEXT_PUBLIC_ for secrets.
- Server components by default; "use client" only when needed (state, effects, events).
- Before finishing UI work: `npm run lint && npm run typecheck && npm test`, then screenshots at
  1280 and 768 px with Playwright MCP.
