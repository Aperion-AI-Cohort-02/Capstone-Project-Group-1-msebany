"use client"

import { FilePlusIcon } from "lucide-react"
import { cn } from "cn"
import { forwardRef, useId, useRef, useState, type DragEvent } from "react"

import { ALLOWED_UPLOAD_LABEL, MAX_UPLOAD_BYTES, MAX_UPLOAD_FILES } from "@/lib/uploads"

const ACCEPT = ".pdf,.docx,.png,.jpg,.jpeg"

/**
 * Where documents come in: drop files on it, or press it (click, Enter or Space) to open the
 * file picker. The input itself is hidden and out of the tab order; the button is the control.
 */
export const DropZone = forwardRef<
  HTMLButtonElement,
  { onFiles: (files: File[]) => void; disabled?: boolean }
>(function DropZone({ onFiles, disabled = false }, ref) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const limitsId = useId()

  const take = (list: FileList | null) => {
    if (list && list.length > 0) onFiles(Array.from(list))
  }

  const onDragOver = (e: DragEvent) => {
    if (disabled) return
    e.preventDefault()
    e.dataTransfer.dropEffect = "copy"
    setOver(true)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setOver(false)
    if (!disabled) take(e.dataTransfer.files)
  }

  return (
    <div onDragOver={onDragOver} onDragLeave={() => setOver(false)} onDrop={onDrop}>
      <button
        ref={ref}
        type="button"
        disabled={disabled}
        aria-describedby={limitsId}
        onClick={() => inputRef.current?.click()}
        className={cn(
          "group flex w-full flex-col items-center gap-3 rounded-lg border-2 border-dashed border-input bg-card px-6 py-10 text-center transition-colors outline-none motion-reduce:transition-none",
          "hover:border-primary/60 hover:bg-accent/40 focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/40",
          "disabled:cursor-not-allowed disabled:opacity-60",
          over && "border-primary bg-accent"
        )}
      >
        <FilePlusIcon aria-hidden className="size-8 text-primary" strokeWidth={1.5} />
        <span className="max-w-md text-base font-medium text-balance">
          {over
            ? "Drop to add these documents"
            : "Drop the referral order, insurance card, clinical note and therapy record here"}
        </span>
        <span className="text-sm text-muted-foreground">
          or{" "}
          <span className="font-medium text-primary underline-offset-4 group-hover:underline">
            choose files
          </span>
        </span>
        <span id={limitsId} className="text-xs text-muted-foreground">
          {ALLOWED_UPLOAD_LABEL}, up to {MAX_UPLOAD_FILES} files of{" "}
          {MAX_UPLOAD_BYTES / (1024 * 1024)} MB each
        </span>
      </button>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={ACCEPT}
        tabIndex={-1}
        aria-hidden
        data-testid="file-input"
        className="sr-only"
        onChange={(e) => {
          take(e.currentTarget.files)
          e.currentTarget.value = "" // picking the same file again fires change again
        }}
      />
    </div>
  )
})
