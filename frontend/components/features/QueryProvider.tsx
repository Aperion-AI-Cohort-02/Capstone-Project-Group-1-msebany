"use client"

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useEffect, useState, type ReactNode } from "react"

import { ApiError, onSessionEnded } from "@/lib/api/client"

/** Client errors (4xx: not found, not signed in, conflict...) will not change on retry. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ApiError && error.status < 500) return false
  return failureCount < 2
}

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { staleTime: 30_000, retry: shouldRetry, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  })
}

/** One QueryClient per browser tab, for the signed-in pages (app/(app)/layout.tsx). An API
 * answer that the session has ended (401 session_revoked or not_signed_in) signs out once and
 * opens /login?reason=ended (endSession, the layout's server action), instead of leaving error
 * messages on a dead page. */
export function QueryProvider({
  children,
  endSession,
}: {
  children: ReactNode
  endSession?: () => Promise<void>
}) {
  const [client] = useState(makeQueryClient)
  useEffect(() => {
    if (!endSession) return
    let ending = false
    return onSessionEnded(() => {
      if (ending) return
      ending = true
      void endSession()
    })
  }, [endSession])
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}
