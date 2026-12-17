"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useRef, useState } from "react"

import {
  api,
  API_BASE,
  ApiError,
  toApiError,
  unwrap,
  type ApprovalRequest,
  type CaseDetail,
  type CreateCaseRequest,
} from "@/lib/api/client"
import type { operations } from "@/lib/api/schema"
import { readSse } from "@/lib/api/sse"

export type CaseListParams = NonNullable<operations["list_cases_cases_get"]["parameters"]["query"]>

export const caseKeys = {
  all: ["cases"] as const,
  lists: () => [...caseKeys.all, "list"] as const,
  list: (params: CaseListParams) => [...caseKeys.lists(), params] as const,
  detail: (caseId: string) => [...caseKeys.all, "detail", caseId] as const,
  // Not under detail(): refetching a case must not refetch the document text it cites.
  documentPage: (caseId: string, docId: number, page: number | null) =>
    [...caseKeys.all, "document-page", caseId, docId, page] as const,
  packet: (caseId: string) => [...caseKeys.all, "packet", caseId] as const,
}

/** GET /cases (filter by status, search q, page). */
export function useCases(params: CaseListParams = {}) {
  return useQuery({
    queryKey: caseKeys.list(params),
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/cases", { params: { query: params }, signal })),
  })
}

/** GET /cases/{id}. Disabled until there is an id. */
export function useCase(caseId: string | undefined) {
  return useQuery({
    queryKey: caseKeys.detail(caseId ?? ""),
    enabled: !!caseId,
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/cases/{case_id}", { params: { path: { case_id: caseId! } }, signal })),
  })
}

/** GET /cases/{id}/documents/{doc_id}/text: one page of a document as numbered lines
 * (page null for a DOCX, which has none). A stored document never changes, so it is not
 * refetched while cached. Disabled until there is a document id. */
export function useDocumentPage(caseId: string, docId: number | undefined, page: number | null) {
  return useQuery({
    queryKey: caseKeys.documentPage(caseId, docId ?? 0, page),
    enabled: docId != null,
    staleTime: Infinity,
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/cases/{case_id}/documents/{doc_id}/text", {
          params: {
            path: { case_id: caseId, doc_id: docId! },
            query: page == null ? {} : { page },
          },
          signal,
        })
      ),
  })
}

/** GET /cases/{id}/packet: the approved packet (letter, claims, readiness). A case without
 * one answers 404 packet_not_found (an ApiError, not retried). */
export function usePacket(caseId: string) {
  return useQuery({
    queryKey: caseKeys.packet(caseId),
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/cases/{case_id}/packet", { params: { path: { case_id: caseId } }, signal })
      ),
  })
}

/** The approved packet's PDF, through the /api proxy (served as a download). */
export function packetPdfUrl(caseId: string): string {
  return `${API_BASE}/cases/${encodeURIComponent(caseId)}/packet.pdf`
}

/** POST /cases: a new case from uploaded Blob files or from a sample case (not both).
 * Resolves with {case_id}; the case list is refetched. */
export function useCreateCase() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: CreateCaseRequest) => unwrap(await api.POST("/cases", { body })),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: caseKeys.lists() })
    },
  })
}

/** POST /cases/{id}/approval. The reviewer is added by the server proxy from the login.
 * The returned case replaces the cached one; the list and the packet are refetched. */
export function useApprove(caseId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (body: ApprovalRequest) =>
      unwrap(
        await api.POST("/cases/{case_id}/approval", {
          params: { path: { case_id: caseId } },
          body,
        })
      ),
    onSuccess: (detail: CaseDetail) => {
      queryClient.setQueryData(caseKeys.detail(caseId), detail)
      void queryClient.invalidateQueries({ queryKey: caseKeys.lists() })
      void queryClient.invalidateQueries({ queryKey: caseKeys.packet(caseId) })
    },
  })
}

// ---------------------------------------------------------------------------
// Runs (Server-Sent Events from POST /cases/{id}/runs; see api/routes/runs.py)
// ---------------------------------------------------------------------------

export type RunEvent =
  | { type: "run_started"; case_id: string; run_id: string; trace_url: string | null }
  | { type: "step_finished"; case_id: string; node: string }
  | { type: "awaiting_approval"; case_id: string }
  | { type: "finished"; case_id: string }
  | { type: "error"; case_id: string; message: string }

export type RunStatus = "idle" | "running" | "awaiting_approval" | "finished" | "error"

export type RunState = {
  status: RunStatus
  events: RunEvent[]
  traceUrl: string | null
  error: ApiError | null
}

const IDLE: RunState = { status: "idle", events: [], traceUrl: null, error: null }
const RUN_TYPES = new Set([
  "run_started",
  "step_finished",
  "awaiting_approval",
  "finished",
  "error",
])
const STREAM_ENDED = "The connection closed before the run finished. Start it again to continue."

function toRunEvent(event: string, data: string): RunEvent | null {
  if (!RUN_TYPES.has(event)) return null
  try {
    return { type: event, ...(JSON.parse(data) as object) } as RunEvent
  } catch {
    return null
  }
}

/**
 * Starts (or continues) the case's run and follows its progress. `start()` resolves when the
 * stream ends; progress is in `status` and `events`. A run already in progress is a 409
 * ApiError ("run_in_progress"). The stream is cancelled on unmount or by `cancel()`; the
 * backend keeps every finished step, so starting again continues where it stopped.
 */
export function useStartRun(caseId: string) {
  const queryClient = useQueryClient()
  const [state, setState] = useState<RunState>(IDLE)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => () => abortRef.current?.abort(), [])

  const cancel = useCallback(() => abortRef.current?.abort(), [])

  const start = useCallback(async () => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setState({ ...IDLE, status: "running" })

    const fail = (error: ApiError) => setState((s) => ({ ...s, status: "error", error }))

    try {
      const { response, data, error } = await api.POST("/cases/{case_id}/runs", {
        params: { path: { case_id: caseId } },
        parseAs: "stream",
        signal: controller.signal,
      })
      if (!response.ok || !data) {
        fail(toApiError(response, error))
        return
      }
      let ended = false
      for await (const message of readSse(data, controller.signal)) {
        const event = toRunEvent(message.event, message.data)
        if (!event) continue
        setState((s) => {
          const next: RunState = { ...s, events: [...s.events, event] }
          if (event.type === "run_started") next.traceUrl = event.trace_url ?? null
          if (event.type === "awaiting_approval" || event.type === "finished") {
            next.status = event.type
          }
          if (event.type === "error") {
            next.status = "error"
            next.error = new ApiError(200, "run_failed", event.message)
          }
          return next
        })
        if (
          event.type === "awaiting_approval" ||
          event.type === "finished" ||
          event.type === "error"
        ) {
          ended = true
        }
      }
      if (!ended && !controller.signal.aborted) {
        fail(new ApiError(0, "stream_ended", STREAM_ENDED))
      }
    } catch (e) {
      if (controller.signal.aborted) return
      fail(e instanceof ApiError ? e : new ApiError(0, "network_error", STREAM_ENDED))
    } finally {
      if (abortRef.current === controller) abortRef.current = null
      if (!controller.signal.aborted) {
        void queryClient.invalidateQueries({ queryKey: caseKeys.detail(caseId) })
        void queryClient.invalidateQueries({ queryKey: caseKeys.lists() })
      }
    }
  }, [caseId, queryClient])

  return { ...state, isRunning: state.status === "running", start, cancel }
}
