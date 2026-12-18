import { QueryClientProvider } from "@tanstack/react-query"
import { render } from "@testing-library/react"
import type { ReactElement, ReactNode } from "react"
import { vi } from "vitest"

import { makeQueryClient } from "@/components/features/QueryProvider"
import { SessionRoleProvider } from "@/components/features/SessionRoleProvider"
import type { AdminUser } from "@/lib/api/client"

export type FetchMock = ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

/** Renders as admin1 (id "admin-id") with a fresh query client that does not retry. */
export function renderAsAdmin(ui: ReactElement) {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <SessionRoleProvider person={{ id: "admin-id", username: "admin1", role: "admin" }}>
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    </SessionRoleProvider>
  )
  return { client, ...render(ui, { wrapper: Wrapper }) }
}

export const json = (body: unknown, status = 200) => Response.json(body, { status })

export const apiError = (status: number, code: string, message: string) =>
  json({ error: { code, message } }, status)

export const userList = (items: AdminUser[]) =>
  json({ items, total: items.length, offset: 0, limit: 25 })

/** Route a mocked fetch by "METHOD /path" (the /api prefix left out). */
export function routeFetch(
  fetchMock: FetchMock,
  routes: Record<string, (request: Request) => Response | Promise<Response>>
) {
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request.url)
    const key = `${request.method} ${url.pathname.replace(/^\/api/, "")}`
    const handler = routes[key]
    if (!handler) return apiError(404, "not_mocked", `No mock for ${key}`)
    return handler(request)
  })
}
