"use client"

import { CheckIcon, CopyIcon, MailCheckIcon, MailXIcon } from "lucide-react"
import { useId, useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { formatDateTime } from "@/lib/admin-users"

export type OneTimeLink = {
  kind: "invite" | "reset"
  url: string
  emailSent: boolean
  /** Who the link is for, as dialogs name the person. */
  name: string
  /** The display name alone, for "Send it only to Carla". */
  firstName: string
  expiresAt?: string | null
}

const TEXT = {
  invite: { title: "Invite created", what: "invite link" },
  reset: { title: "Reset link created", what: "password reset link" },
} as const

/**
 * The one-time invite or reset link, right after the admin created it. It is shown only here
 * (the server never returns it again), with a Copy button and whether the email went out.
 * Closing the dialog drops it; nothing keeps it.
 */
export function OneTimeLinkDialog({
  link,
  onClose,
}: {
  link: OneTimeLink | null
  onClose: () => void
}) {
  const inputId = useId()
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null)
  const text = link ? TEXT[link.kind] : TEXT.invite
  const expires = formatDateTime(link?.expiresAt)

  const copy = async () => {
    if (!link) return
    try {
      await navigator.clipboard.writeText(link.url)
      setCopied("yes")
    } catch {
      setCopied("failed")
    }
  }

  return (
    <Dialog
      open={!!link}
      onOpenChange={(open) => {
        if (!open) {
          setCopied(null)
          onClose()
        }
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{text.title}</DialogTitle>
          <DialogDescription>
            {link?.emailSent ? (
              <span className="flex gap-2">
                <MailCheckIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-success" />
                <span>
                  We emailed the {text.what} to {link.name}. It works once
                  {expires ? ` and expires on ${expires}` : ""}.
                </span>
              </span>
            ) : (
              <span className="flex gap-2">
                <MailXIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
                <span>
                  No email was sent. Copy the {text.what} and give it to {link?.name} yourself. It
                  works once{expires ? ` and expires on ${expires}` : ""}.
                </span>
              </span>
            )}
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2">
          <label htmlFor={inputId} className="text-sm font-medium">
            One-time link
          </label>
          <div className="flex gap-2">
            <Input
              id={inputId}
              readOnly
              value={link?.url ?? ""}
              className="font-mono text-xs"
              onFocus={(e) => e.currentTarget.select()}
            />
            <Button type="button" variant="outline" onClick={() => void copy()}>
              {copied === "yes" ? (
                <CheckIcon aria-hidden data-icon="inline-start" />
              ) : (
                <CopyIcon aria-hidden data-icon="inline-start" />
              )}
              {copied === "yes" ? "Copied" : "Copy link"}
            </Button>
          </div>
          <p aria-live="polite" className="text-sm text-muted-foreground">
            {copied === "failed"
              ? "Could not copy. Select the link and copy it by hand."
              : `This link is shown only now. Send it only to ${link?.firstName ?? "this person"}.`}
          </p>
        </div>
        <DialogFooter>
          <Button
            type="button"
            onClick={() => {
              setCopied(null)
              onClose()
            }}
          >
            Done
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
