import { render, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { apiFetch } from "@/lib/api/client"

import { QueryProvider } from "./QueryProvider"

afterEach(() => vi.unstubAllGlobals())

const revoked = () =>
  Response.json(
    { error: { code: "session_revoked", message: "Your session has ended." } },
    { status: 401 }
  )

describe("QueryProvider", () => {
  it("ends the session once, however many calls are refused", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => revoked())
    )
    const endSession = vi.fn(async () => {})
    const { unmount } = render(<QueryProvider endSession={endSession}>page</QueryProvider>)
    await Promise.all([apiFetch("/api/cases"), apiFetch("/api/cases/kpis")])
    await waitFor(() => expect(endSession).toHaveBeenCalledOnce())
    unmount()

    // After unmount the handler is gone.
    await apiFetch("/api/cases")
    expect(endSession).toHaveBeenCalledOnce()
  })
})
