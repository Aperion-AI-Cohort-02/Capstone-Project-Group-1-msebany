"use client"

import { ChevronDownIcon, CircleAlertIcon, LoaderCircleIcon } from "lucide-react"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useId, useReducer, useRef, useState } from "react"
import { toast } from "sonner"

import { DropZone } from "@/components/features/DropZone"
import { UploadFileList, type UploadRow } from "@/components/features/UploadFileList"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { useCreateCase } from "@/hooks/use-cases"
import { ApiError } from "@/lib/api/client"
import { uploadToBlob } from "@/lib/blob-upload"
import { SAMPLE_CASES } from "@/lib/samples"
import { asOfSchema, resolveUploadType, validateSelection } from "@/lib/upload-validation"

/** Files uploading at the same time. */
const PARALLEL_UPLOADS = 3

type Action =
  | { type: "add"; rows: UploadRow[] }
  | { type: "remove"; id: string }
  | { type: "uploading"; id: string }
  | { type: "progress"; id: string; progress: number }
  | { type: "uploaded"; id: string; url: string }
  | { type: "failed"; id: string; error: string }

export function rowsReducer(rows: UploadRow[], action: Action): UploadRow[] {
  const patch = (id: string, change: Partial<UploadRow>) =>
    rows.map((r) => (r.id === id ? { ...r, ...change } : r))
  switch (action.type) {
    case "add":
      return [...rows, ...action.rows]
    case "remove":
      return rows.filter((r) => r.id !== action.id)
    case "uploading":
      return patch(action.id, { status: "uploading", progress: 0, error: null })
    case "progress":
      return patch(action.id, { progress: action.progress })
    case "uploaded":
      return patch(action.id, { status: "uploaded", progress: 100, url: action.url })
    case "failed":
      return patch(action.id, { status: "error", progress: 0, error: action.error })
  }
}

type Phase = "idle" | "uploading" | "creating"

const message = (e: unknown, fallback: string) => (e instanceof ApiError ? e.message : fallback)

/**
 * The New case screen (wireframe 2): documents in, an as-of date, then "Start preparation"
 * uploads every file to Blob, creates the case and opens it, where the run starts. "Use a
 * sample case" creates a case from one of the synthetic cases instead. initialSample (from
 * /cases/new?sample=case_019, e.g. a route miss on the Evaluation page) offers that dataset case
 * first; nothing is created until the reviewer clicks "Use this sample".
 */
export function NewCaseForm({ initialSample }: { initialSample?: string } = {}) {
  const router = useRouter()
  const createCase = useCreateCase()
  const [rows, dispatch] = useReducer(rowsReducer, [])
  const [phase, setPhase] = useState<Phase>("idle")
  const [asOf, setAsOf] = useState("")
  const [formError, setFormError] = useState<string | null>(null)
  const [announcement, setAnnouncement] = useState("")

  const nextId = useRef(0)
  const rowsRef = useRef(rows)
  const abortRef = useRef<AbortController | null>(null)
  const dropZoneRef = useRef<HTMLButtonElement>(null)
  const removeButtons = useRef(new Map<string, HTMLButtonElement>())
  const formErrorRef = useRef<HTMLDivElement>(null)
  const asOfId = useId()

  useEffect(() => {
    rowsRef.current = rows
  }, [rows])
  useEffect(() => () => abortRef.current?.abort(), [])

  const asOfCheck = asOfSchema.safeParse(asOf)
  const asOfError = asOfCheck.success ? null : (asOfCheck.error.issues[0]?.message ?? null)
  const busy = phase !== "idle"

  const showFormError = (text: string) => {
    setFormError(text)
    // Moved after paint so the alert exists; focus tells keyboard users where the problem is.
    requestAnimationFrame(() => formErrorRef.current?.focus())
  }

  const addFiles = (files: File[]) => {
    setFormError(null)
    const checked = validateSelection(
      rowsRef.current.map((r) => r.file),
      files
    )
    const added: UploadRow[] = checked.map(({ file, error }) => ({
      id: `f${nextId.current++}`,
      file,
      status: error ? "invalid" : "ready",
      progress: 0,
      error,
      url: null,
    }))
    if (added.length === 0) return
    dispatch({ type: "add", rows: added })
    const bad = added.filter((r) => r.status === "invalid").length
    setAnnouncement(
      `${added.length} ${added.length === 1 ? "file" : "files"} added` +
        (bad ? `, ${bad} can't be used` : "")
    )
  }

  const removeRow = (id: string) => {
    const index = rows.findIndex((r) => r.id === id)
    const name = rows[index]?.file.name
    const next = rows[index + 1] ?? rows[index - 1]
    dispatch({ type: "remove", id })
    setAnnouncement(name ? `${name} removed` : "")
    requestAnimationFrame(() => {
      const target = next ? removeButtons.current.get(next.id) : undefined
      ;(target ?? dropZoneRef.current)?.focus()
    })
  }

  const uploadRow = useCallback(async (row: UploadRow, signal: AbortSignal) => {
    dispatch({ type: "uploading", id: row.id })
    try {
      const url = await uploadToBlob(
        row.file,
        resolveUploadType(row.file) ?? row.file.type,
        (p) => dispatch({ type: "progress", id: row.id, progress: p }),
        signal
      )
      dispatch({ type: "uploaded", id: row.id, url })
      return url
    } catch (e) {
      if (signal.aborted) throw e
      dispatch({
        type: "failed",
        id: row.id,
        error: message(e, "The upload did not finish. Check your connection and retry."),
      })
      return null
    }
  }, [])

  /** Uploads the given rows, a few at a time. Resolves with each row's URL (null = failed). */
  const uploadAll = async (todo: UploadRow[]) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const urls = new Map<string, string | null>()
    let cursor = 0
    let done = 0
    const worker = async () => {
      while (cursor < todo.length) {
        const row = todo[cursor++]!
        urls.set(row.id, await uploadRow(row, controller.signal))
        done += 1
        setAnnouncement(`${done} of ${todo.length} uploaded`)
      }
    }
    await Promise.all(Array.from({ length: Math.min(PARALLEL_UPLOADS, todo.length) }, worker))
    return urls
  }

  const created = (caseId: string) => {
    toast.success(`Preparation started for ${caseId}`, {
      description: "The documents are being read now. Each step appears as it finishes.",
    })
    router.push(`/cases/${encodeURIComponent(caseId)}?start=1`)
  }

  const createFrom = async (body: Parameters<typeof createCase.mutateAsync>[0]) => {
    setPhase("creating")
    setAnnouncement("Creating the case")
    try {
      const { case_id } = await createCase.mutateAsync(body)
      created(case_id)
    } catch (e) {
      setPhase("idle")
      showFormError(
        message(e, "The case could not be created. Check your connection and try again.")
      )
    }
  }

  const start = async () => {
    setFormError(null)
    const current = rowsRef.current
    const invalid = current.filter((r) => r.status === "invalid")
    if (current.length === 0) {
      showFormError("Add at least one document, or use a sample case.")
      return
    }
    if (invalid.length > 0) {
      const names = invalid.map((r) => r.file.name).join(", ")
      showFormError(
        `Remove ${invalid.length === 1 ? "the file" : `the ${invalid.length} files`} that can't be used: ${names}.`
      )
      return
    }
    if (asOfError) {
      showFormError(`Check the request date. ${asOfError}`)
      return
    }

    setPhase("uploading")
    const todo = current.filter((r) => r.status !== "uploaded")
    let urls: Map<string, string | null>
    try {
      urls = await uploadAll(todo)
    } catch {
      return // aborted: the page is going away
    }
    const failed = todo.filter((r) => !urls.get(r.id)).length
    if (failed > 0) {
      setPhase("idle")
      showFormError(
        `${failed} ${failed === 1 ? "file" : "files"} did not upload. Retry ${failed === 1 ? "it" : "them"} or remove ${failed === 1 ? "it" : "them"}, then start again.`
      )
      return
    }
    const files = current.map((r) => ({ url: (r.url ?? urls.get(r.id))!, name: r.file.name }))
    await createFrom({ files, as_of: asOf || null })
  }

  const retryRow = async (id: string) => {
    const row = rowsRef.current.find((r) => r.id === id)
    if (!row) return
    setFormError(null)
    setPhase("uploading")
    try {
      await uploadAll([row])
    } catch {
      return
    }
    setPhase("idle")
  }

  const pickSample = (sampleId: string) => {
    if (asOfError) {
      showFormError(`Check the request date. ${asOfError}`)
      return
    }
    setFormError(null)
    void createFrom({ sample_case: sampleId, as_of: asOf || null })
  }

  const startLabel =
    phase === "uploading"
      ? "Uploading…"
      : phase === "creating"
        ? "Creating case…"
        : "Start preparation"

  return (
    <div className="flex flex-col gap-4">
      {initialSample ? (
        <div className="flex flex-col gap-3 rounded-lg border border-info/30 bg-info-muted px-4 py-3 text-sm sm:flex-row sm:items-center sm:justify-between">
          <p>
            Starting from sample case <span className="font-mono font-medium">{initialSample}</span>{" "}
            (from Evaluation). Set the request date below if needed, then use this sample.
          </p>
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => pickSample(initialSample)}
          >
            Use this sample
          </Button>
        </div>
      ) : null}

      <DropZone ref={dropZoneRef} onFiles={addFiles} disabled={busy} />

      <UploadFileList
        rows={rows}
        busy={busy}
        onRemove={removeRow}
        onRetry={(id) => void retryRow(id)}
        removeRef={(id, el) => {
          if (el) removeButtons.current.set(id, el)
          else removeButtons.current.delete(id)
        }}
      />

      {formError ? (
        <div
          ref={formErrorRef}
          role="alert"
          tabIndex={-1}
          className="flex gap-2 rounded-lg border border-destructive/30 bg-destructive-muted px-3 py-2 text-sm outline-none focus-visible:ring-3 focus-visible:ring-ring/40"
        >
          <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
          <p>{formError}</p>
        </div>
      ) : null}

      <div className="flex flex-col gap-4 border-t pt-4 sm:flex-row sm:items-end sm:justify-between">
        <Field data-invalid={!!asOfError} className="w-full sm:max-w-56">
          <FieldLabel htmlFor={asOfId}>Request date (as of)</FieldLabel>
          <FieldDescription id={`${asOfId}-hint`}>Leave empty for today.</FieldDescription>
          <Input
            id={asOfId}
            type="date"
            value={asOf}
            disabled={busy}
            aria-invalid={!!asOfError}
            aria-describedby={`${asOfId}-hint`}
            onChange={(e) => setAsOf(e.currentTarget.value)}
          />
          {asOfError ? <FieldError>{asOfError}</FieldError> : null}
        </Field>

        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button type="button" variant="outline" size="lg" disabled={busy}>
                Use a sample case
                <ChevronDownIcon aria-hidden data-icon="inline-end" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-72">
              {SAMPLE_CASES.map((s) => (
                <DropdownMenuItem
                  key={s.id}
                  onSelect={() => pickSample(s.id)}
                  className="flex flex-col items-start gap-0.5"
                >
                  <span className="font-medium">{s.label}</span>
                  <span className="text-xs text-muted-foreground">{s.description}</span>
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
          <Button type="button" size="lg" onClick={() => void start()} disabled={busy}>
            {busy ? (
              <LoaderCircleIcon aria-hidden className="animate-spin motion-reduce:animate-none" />
            ) : null}
            {startLabel}
          </Button>
        </div>
      </div>

      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
    </div>
  )
}
