"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  FilePenLineIcon,
  InfoIcon,
  LoaderCircleIcon,
  RouteIcon,
  ShieldCheckIcon,
  XCircleIcon,
} from "lucide-react"
import { useRouter } from "next/navigation"
import { useState } from "react"
import { useForm } from "react-hook-form"
import { toast } from "sonner"
import { z } from "zod"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { useCan } from "@/components/features/SessionRoleProvider"
import { Textarea } from "@/components/ui/textarea"
import { useDecision } from "@/hooks/use-cases"
import type { ApprovalRequest, CaseDetail } from "@/lib/api/client"
import { ROUTE_LABELS, reviewerLabel } from "@/lib/review-labels"

export const NOTE_MAX = 2000

const noteSchema = z.object({
  note: z
    .string()
    .trim()
    .min(1, "Write a short note: the requester needs to know why.")
    .max(NOTE_MAX, `Keep the note under ${NOTE_MAX} characters.`),
})
type NoteValues = z.infer<typeof noteSchema>

type NoteDecision = Exclude<ApprovalRequest["decision"], "approved">
type Open = "approved" | NoteDecision | null

const NOTE_DIALOG: Record<NoteDecision, { title: string; description: string; confirm: string }> = {
  rejected: {
    title: "Reject this case?",
    description: "Nothing is saved and no packet is made. Say why, for the record.",
    confirm: "Reject case",
  },
  changes_requested: {
    title: "Request changes?",
    description: "No packet is made. Say what has to change before it can be approved.",
    confirm: "Request changes",
  },
}

const DECIDED: Record<ApprovalRequest["decision"], { label: string; Icon: typeof InfoIcon }> = {
  approved: { label: "Approved", Icon: CircleCheckIcon },
  rejected: { label: "Rejected", Icon: XCircleIcon },
  changes_requested: { label: "Changes requested", Icon: FilePenLineIcon },
}

/**
 * The review's decision (wireframe 4): Approve packet (a dialog repeating route, QA result and
 * the disclaimer), Request changes and Reject (a dialog with a required note). The decision is
 * shown at once and rolled back if the request fails (useDecision); after an approval the
 * packet page opens. Nothing here sends anything to a payer: approval only saves the packet.
 */
export function ApprovalActions({
  detail,
  disclaimer,
}: {
  detail: CaseDetail
  disclaimer: string
}) {
  const router = useRouter()
  const canDecide = useCan("cases:decide")
  const decision = useDecision(detail.case_id)
  const [open, setOpen] = useState<Open>(null)

  const decide = (body: ApprovalRequest) => {
    setOpen(null)
    decision.mutate(body, {
      onSuccess: () => {
        if (body.decision === "approved") {
          router.push(`/cases/${encodeURIComponent(detail.case_id)}/packet`)
        }
      },
      onError: (error) => {
        toast.error("The decision was not saved", { description: error.message })
      },
    })
  }

  return (
    <section
      aria-labelledby="decision-heading"
      className="sticky bottom-0 z-10 mt-6 flex flex-col gap-3 border-t bg-background py-4"
    >
      <h2 id="decision-heading" className="sr-only">
        Decision
      </h2>

      {decision.isError && detail.waiting_for_approval ? (
        <div
          role="alert"
          className="flex flex-col gap-2 rounded-lg border border-destructive/30 bg-destructive-muted p-3 text-sm sm:flex-row sm:items-center sm:justify-between"
        >
          <p className="flex gap-2">
            <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
            <span>
              <span className="font-medium">The decision was not saved.</span>{" "}
              {decision.error.message} The case is unchanged; try again.
            </span>
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => decision.variables && decide(decision.variables)}
          >
            Retry
          </Button>
        </div>
      ) : null}

      <div aria-live="polite" className="contents">
        {detail.waiting_for_approval && !canDecide ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <InfoIcon aria-hidden className="size-4 shrink-0" />
            Waiting for a reviewer. Your role can read this case but cannot approve, reject or
            request changes.
          </p>
        ) : detail.waiting_for_approval ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
            <Button
              type="button"
              variant="outline"
              onClick={() => setOpen("changes_requested")}
              disabled={decision.isPending}
            >
              <FilePenLineIcon aria-hidden data-icon="inline-start" />
              Request changes
            </Button>
            <Button
              type="button"
              variant="outline"
              className="text-destructive hover:text-destructive"
              onClick={() => setOpen("rejected")}
              disabled={decision.isPending}
            >
              <XCircleIcon aria-hidden data-icon="inline-start" />
              Reject
            </Button>
            <Button type="button" onClick={() => setOpen("approved")} disabled={decision.isPending}>
              <ShieldCheckIcon aria-hidden data-icon="inline-start" />
              Approve packet
            </Button>
          </div>
        ) : (
          <Decided detail={detail} saving={decision.isPending} />
        )}
      </div>

      <ApproveDialog
        open={open === "approved"}
        onOpenChange={(o) => setOpen(o ? "approved" : null)}
        detail={detail}
        disclaimer={disclaimer}
        onConfirm={() => decide({ decision: "approved", note: null })}
      />
      {(["changes_requested", "rejected"] as const).map((kind) => (
        <NoteDialog
          key={kind}
          kind={kind}
          open={open === kind}
          onOpenChange={(o) => setOpen(o ? kind : null)}
          onConfirm={(note) => decide({ decision: kind, note })}
        />
      ))}
    </section>
  )
}

function Decided({ detail, saving }: { detail: CaseDetail; saving: boolean }) {
  const a = detail.approval
  if (a.decision === "pending") {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <CircleDashedIcon aria-hidden className="size-4" />
        This case is not waiting for a decision.
      </p>
    )
  }
  const { label, Icon } = DECIDED[a.decision]
  const tone =
    a.decision === "approved"
      ? "text-success"
      : a.decision === "rejected"
        ? "text-destructive"
        : "text-warning"
  return (
    <div className="flex flex-col gap-1 text-sm">
      <p className="flex flex-wrap items-center gap-2">
        {saving ? (
          <LoaderCircleIcon aria-hidden className="size-4 animate-spin text-muted-foreground" />
        ) : (
          <Icon aria-hidden className={`size-4 ${tone}`} />
        )}
        <span className="font-medium">{label}</span>
        {saving ? (
          <span className="text-muted-foreground">Saving the decision…</span>
        ) : a.reviewer ? (
          <span className="text-muted-foreground">
            by {reviewerLabel(a.reviewer, detail.reviewer_account_closed)}
            {a.decided_at ? ` · ${formatWhen(a.decided_at)}` : null}
          </span>
        ) : null}
      </p>
      {a.note ? (
        <p className="text-muted-foreground">
          Note: <span className="whitespace-pre-wrap text-foreground">{a.note}</span>
        </p>
      ) : null}
    </div>
  )
}

function formatWhen(iso: string): string {
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })
}

function ApproveDialog({
  open,
  onOpenChange,
  detail,
  disclaimer,
  onConfirm,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  detail: CaseDetail
  disclaimer: string
  onConfirm: () => void
}) {
  const route = detail.readiness?.route
  const qa = detail.packet?.qa
  const QaIcon = !qa ? CircleDashedIcon : qa.passed ? CircleCheckIcon : CircleAlertIcon
  const qaTone = !qa ? "text-muted-foreground" : qa.passed ? "text-success" : "text-destructive"
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Approve the packet for {detail.case_id}?</DialogTitle>
          <DialogDescription>
            Approval saves the packet and its PDF for your records. It is not sent anywhere.
          </DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
          <dt className="flex items-center gap-1.5 text-muted-foreground">
            <RouteIcon aria-hidden className="size-4" />
            Route
          </dt>
          <dd className="font-medium">{route ? ROUTE_LABELS[route] : "Not set"}</dd>
          <dt className="flex items-center gap-1.5 text-muted-foreground">
            <QaIcon aria-hidden className={`size-4 ${qaTone}`} />
            QA result
          </dt>
          <dd className="font-medium">
            {!qa ? "QA not run yet" : qa.passed ? "QA passed" : "QA found issues"}
          </dd>
        </dl>
        <p className="flex gap-2 rounded-lg border border-info/30 bg-info-muted px-3 py-2 text-sm">
          <InfoIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
          {disclaimer}
        </p>
        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline">
              Cancel
            </Button>
          </DialogClose>
          <Button type="button" onClick={onConfirm}>
            <ShieldCheckIcon aria-hidden data-icon="inline-start" />
            Approve packet
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function NoteDialog({
  kind,
  open,
  onOpenChange,
  onConfirm,
}: {
  kind: NoteDecision
  open: boolean
  onOpenChange: (open: boolean) => void
  onConfirm: (note: string) => void
}) {
  const text = NOTE_DIALOG[kind]
  const form = useForm<NoteValues>({
    resolver: zodResolver(noteSchema),
    defaultValues: { note: "" },
  })
  const error = form.formState.errors.note
  const id = `note-${kind}`

  const submit = form.handleSubmit(({ note }) => {
    onConfirm(note)
    form.reset()
  })

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) form.clearErrors()
        onOpenChange(o)
      }}
    >
      <DialogContent className="sm:max-w-md">
        <form onSubmit={submit} noValidate className="grid gap-4">
          <DialogHeader>
            <DialogTitle>{text.title}</DialogTitle>
            <DialogDescription>{text.description}</DialogDescription>
          </DialogHeader>
          <Field data-invalid={!!error}>
            <FieldLabel htmlFor={id}>Note (required)</FieldLabel>
            <Textarea
              id={id}
              rows={4}
              maxLength={NOTE_MAX}
              aria-invalid={!!error}
              aria-describedby={`${id}-help${error ? ` ${id}-error` : ""}`}
              {...form.register("note")}
            />
            <FieldDescription id={`${id}-help`}>Saved with the decision.</FieldDescription>
            <FieldError id={`${id}-error`} errors={[error]} />
          </Field>
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button
              type="submit"
              className={
                kind === "rejected"
                  ? "bg-destructive text-destructive-foreground hover:bg-destructive/90"
                  : undefined
              }
            >
              {text.confirm}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
