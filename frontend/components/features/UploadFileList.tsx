"use client"

import {
  CircleCheckIcon,
  CircleDashedIcon,
  FileImageIcon,
  FileTextIcon,
  LoaderCircleIcon,
  OctagonXIcon,
  RotateCwIcon,
  TriangleAlertIcon,
  XIcon,
} from "lucide-react"
import { cn } from "cn"

import { Button } from "@/components/ui/button"
import { formatBytes } from "@/lib/upload-validation"

export type RowStatus = "ready" | "invalid" | "uploading" | "uploaded" | "error"

export type UploadRow = {
  id: string
  file: File
  status: RowStatus
  /** 0-100 while uploading. */
  progress: number
  /** Why the file cannot be used (invalid) or did not upload (error). */
  error: string | null
  url: string | null
}

function StatusLabel({ row }: { row: UploadRow }) {
  switch (row.status) {
    case "ready":
      return (
        <span className="flex items-center gap-1.5 text-muted-foreground">
          <CircleDashedIcon aria-hidden className="size-4" />
          Ready
        </span>
      )
    case "uploading":
      return (
        <span
          role="progressbar"
          aria-label={`Uploading ${row.file.name}`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(row.progress)}
          className="flex items-center gap-1.5 text-foreground tabular-nums"
        >
          <LoaderCircleIcon
            aria-hidden
            className="size-4 animate-spin text-primary motion-reduce:animate-none"
          />
          {Math.round(row.progress)}%
        </span>
      )
    case "uploaded":
      return (
        <span className="flex items-center gap-1.5 text-success">
          <CircleCheckIcon aria-hidden className="size-4" />
          Uploaded
        </span>
      )
    case "invalid":
      return (
        <span className="flex items-center gap-1.5 text-destructive">
          <OctagonXIcon aria-hidden className="size-4" />
          Can&apos;t be used
        </span>
      )
    case "error":
      return (
        <span className="flex items-center gap-1.5 text-destructive">
          <TriangleAlertIcon aria-hidden className="size-4" />
          Not uploaded
        </span>
      )
  }
}

/**
 * The documents for the new case, one row each. While a file uploads its row fills from the
 * left: the row itself is the progress bar (the fill is decorative; the status text carries the
 * progressbar role for assistive tech).
 */
export function UploadFileList({
  rows,
  busy,
  onRemove,
  onRetry,
  removeRef,
}: {
  rows: UploadRow[]
  busy: boolean
  onRemove: (id: string) => void
  onRetry: (id: string) => void
  removeRef: (id: string, el: HTMLButtonElement | null) => void
}) {
  if (rows.length === 0) return null
  return (
    <ul aria-label="Documents" className="divide-y overflow-hidden rounded-lg border bg-card">
      {rows.map((row) => {
        const Icon = row.file.type.startsWith("image/") ? FileImageIcon : FileTextIcon
        const problem = row.status === "invalid" || row.status === "error"
        return (
          <li
            key={row.id}
            className={cn(
              "relative isolate border-l-4 border-l-transparent",
              problem && "border-l-destructive bg-destructive-muted/60"
            )}
          >
            {row.status === "uploading" ? (
              <div
                aria-hidden
                className="absolute inset-y-0 left-0 -z-10 bg-primary/10 transition-[width] duration-300 motion-reduce:transition-none"
                style={{ width: `${Math.max(row.progress, 2)}%` }}
              />
            ) : null}
            <div className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 py-3 pr-2 pl-3 sm:grid-cols-[auto_minmax(0,1fr)_5rem_9rem_auto]">
              <Icon aria-hidden className="size-5 text-muted-foreground" strokeWidth={1.5} />
              <span className="truncate font-medium" title={row.file.name}>
                {row.file.name}
              </span>
              <span className="hidden text-right text-sm text-muted-foreground tabular-nums sm:block">
                {row.status === "invalid" && row.file.size === 0
                  ? "--"
                  : formatBytes(row.file.size)}
              </span>
              <span className="col-start-2 row-start-2 text-sm sm:col-start-auto sm:row-start-auto">
                <StatusLabel row={row} />
              </span>
              <div className="col-start-3 row-span-2 row-start-1 flex items-center gap-1 sm:col-start-auto sm:row-span-1 sm:row-start-auto">
                {row.status === "error" ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={busy}
                    onClick={() => onRetry(row.id)}
                    aria-label={`Retry ${row.file.name}`}
                  >
                    <RotateCwIcon aria-hidden data-icon="inline-start" />
                    Retry
                  </Button>
                ) : null}
                <Button
                  ref={(el) => removeRef(row.id, el)}
                  type="button"
                  variant="ghost"
                  size="icon-sm"
                  disabled={busy}
                  onClick={() => onRemove(row.id)}
                  aria-label={`Remove ${row.file.name}`}
                >
                  <XIcon aria-hidden />
                </Button>
              </div>
              {row.error ? (
                <p className="col-span-full pl-8 text-sm text-destructive">{row.error}</p>
              ) : null}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
