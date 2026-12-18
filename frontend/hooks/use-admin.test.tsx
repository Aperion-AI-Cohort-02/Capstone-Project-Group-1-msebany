import { QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { makeQueryClient } from "@/components/features/QueryProvider"
import { ApiError } from "@/lib/api/client"
import { adminUser } from "@/lib/test/admin-fixtures"

import {
  adminKeys,
  useAdminUser,
  useAdminUsers,
  useAuditLog,
  useChangeRole,
  useDeleteUser,
  useInviteUser,
  useUserAction,
  useUserActivity,
} from "./use-admin"

type FetchMock = ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>
let fetchMock: FetchMock

function wrapper() {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  return { client, Wrapper }
}

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const lastRequest = () => fetchMock.mock.calls.at(-1)![0]

describe("useAdminUsers / useAdminUser", () => {
  it("lists users through /api/admin/users, repeating status for each one", async () => {
    fetchMock.mockResolvedValue(Response.json({ items: [], total: 0, offset: 0, limit: 25 }))
    const { Wrapper } = wrapper()
    const { result } = renderHook(
      () => useAdminUsers({ q: "carla", role: "reviewer", status: ["active", "invited"] }),
      { wrapper: Wrapper }
    )
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const url = new URL(lastRequest().url)
    expect(url.pathname).toBe("/api/admin/users")
    expect(url.searchParams.get("q")).toBe("carla")
    expect(url.searchParams.get("role")).toBe("reviewer")
    expect(url.searchParams.getAll("status")).toEqual(["active", "invited"])
  })

  it("reads one user and turns a 404 into an ApiError", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "user_not_found", message: "No such user." } },
        { status: 404 }
      )
    )
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useAdminUser("u-1"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(new URL(lastRequest().url).pathname).toBe("/api/admin/users/u-1")
    expect(result.current.error).toBeInstanceOf(ApiError)
    expect(result.current.error?.code).toBe("user_not_found")
  })
})

describe("useUserActivity", () => {
  it("merges what the person did and what was done to them, newest first", async () => {
    const event = (id: number, at: string, action: string) => ({
      id,
      at,
      action,
      actor_id: null,
      actor_username: null,
      target_type: "user",
      target_id: "u-1",
      target_label: "reviewer1",
      outcome: "success",
      ip: null,
      user_agent: null,
      details: {},
    })
    fetchMock.mockImplementation(async (request) => {
      const url = new URL(request.url)
      const items = url.searchParams.get("actor")
        ? [event(3, "2026-12-17T09:12:00Z", "auth.login"), event(1, "2026-12-15T09:00:00Z", "x")]
        : [
            event(2, "2026-12-16T15:02:00Z", "user.role_changed"),
            event(1, "2026-12-15T09:00:00Z", "x"),
          ]
      return Response.json({ items, total: items.length, offset: 0, limit: 5 })
    })
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useUserActivity("u-1"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(result.current.data?.map((e) => e.id)).toEqual([3, 2, 1])
    const queries = fetchMock.mock.calls.map(([r]) => new URL(r.url).search)
    expect(queries.some((q) => q.includes("actor=u-1"))).toBe(true)
    expect(queries.some((q) => q.includes("target=u-1"))).toBe(true)
  })
})

describe("useAuditLog", () => {
  it("sends the filters and paging as the query string", async () => {
    fetchMock.mockResolvedValue(Response.json({ items: [], total: 0, offset: 50, limit: 50 }))
    const { Wrapper } = wrapper()
    const query = {
      from: "2026-12-10T00:00:00.000Z",
      user: "u-1",
      action: "user.disabled",
      offset: 50,
      limit: 50,
    }
    const { result } = renderHook(() => useAuditLog(query), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const url = new URL(fetchMock.mock.calls[0]![0].url)
    expect(url.pathname).toBe("/api/admin/audit")
    expect(Object.fromEntries(url.searchParams)).toEqual({
      from: "2026-12-10T00:00:00.000Z",
      user: "u-1",
      action: "user.disabled",
      offset: "50",
      limit: "50",
    })
    expect(result.current.data?.total).toBe(0)
  })

  it("turns a 403 into an ApiError", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "forbidden", message: "Your role does not allow this." } },
        { status: 403 }
      )
    )
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useAuditLog({ offset: 0, limit: 50 }), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error).toBeInstanceOf(ApiError)
    expect(result.current.error?.status).toBe(403)
  })
})

describe("admin mutations", () => {
  it("invites with the form values and returns the one-time link without caching it", async () => {
    const user = adminUser({ id: "u-new", status: "invited" })
    fetchMock.mockResolvedValue(
      Response.json(
        { user, invite_url: "https://app.example/invite#t=abc", email_sent: false },
        { status: 201 }
      )
    )
    const { client, Wrapper } = wrapper()
    const { result } = renderHook(() => useInviteUser(), { wrapper: Wrapper })
    const body = {
      username: "cnew",
      display_name: "Carla New",
      email: "carla@example.org",
      role: "reviewer" as const,
    }
    let link: unknown
    await act(async () => {
      link = await result.current.mutateAsync(body)
    })
    expect(lastRequest().method).toBe("POST")
    expect(new URL(lastRequest().url).pathname).toBe("/api/admin/users")
    expect(await lastRequest().json()).toEqual(body)
    expect(link).toMatchObject({ invite_url: "https://app.example/invite#t=abc" })
    expect(client.getQueryData(adminKeys.user("u-new"))).toEqual(user)
    expect(
      JSON.stringify(
        client
          .getQueryCache()
          .getAll()
          .map((q) => q.state.data)
      )
    ).not.toContain("invite#t=")
  })

  it.each([
    ["disable", "/api/admin/users/u-1/disable"],
    ["enable", "/api/admin/users/u-1/enable"],
    ["unlock", "/api/admin/users/u-1/unlock"],
    ["sign-out", "/api/admin/users/u-1/sign-out"],
    ["password-reset", "/api/admin/users/u-1/password-reset"],
    ["invite", "/api/admin/users/u-1/invite"],
  ] as const)("posts %s to %s", async (action, path) => {
    fetchMock.mockResolvedValue(Response.json(adminUser({ id: "u-1" })))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useUserAction(), { wrapper: Wrapper })
    await act(async () => {
      await result.current.mutateAsync({ userId: "u-1", action })
    })
    expect(lastRequest().method).toBe("POST")
    expect(new URL(lastRequest().url).pathname).toBe(path)
  })

  it("changes a role and deletes with the typed username", async () => {
    fetchMock.mockImplementation(async () => Response.json(adminUser({ id: "u-1" })))
    const { Wrapper } = wrapper()
    const role = renderHook(() => useChangeRole(), { wrapper: Wrapper })
    await act(async () => {
      await role.result.current.mutateAsync({ userId: "u-1", role: "viewer" })
    })
    expect(new URL(lastRequest().url).pathname).toBe("/api/admin/users/u-1/role")
    expect(await lastRequest().json()).toEqual({ role: "viewer" })

    const del = renderHook(() => useDeleteUser(), { wrapper: Wrapper })
    await act(async () => {
      await del.result.current.mutateAsync({ userId: "u-1", confirmUsername: "reviewer1" })
    })
    expect(new URL(lastRequest().url).pathname).toBe("/api/admin/users/u-1/delete")
    expect(await lastRequest().json()).toEqual({ confirm_username: "reviewer1" })
  })

  it("passes the server's last_admin refusal on as an ApiError", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "last_admin", message: "At least one active admin must remain." } },
        { status: 409 }
      )
    )
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useUserAction(), { wrapper: Wrapper })
    await act(async () => {
      await result.current.mutateAsync({ userId: "u-1", action: "disable" }).catch(() => {})
    })
    await waitFor(() => expect(result.current.error?.code).toBe("last_admin"))
  })
})
