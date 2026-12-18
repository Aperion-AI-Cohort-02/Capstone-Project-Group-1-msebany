"use client"

import { CircleAlertIcon, LoaderCircleIcon } from "lucide-react"
import { useId, useState } from "react"
import { toast } from "sonner"

import { OneTimeLinkDialog, type OneTimeLink } from "@/components/features/OneTimeLinkDialog"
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
import { Input } from "@/components/ui/input"
import {
  isLinkResult,
  useChangeRole,
  useDeleteUser,
  useUserAction,
  type UserAction,
} from "@/hooks/use-admin"
import {
  personName,
  refusalTitle,
  ROLE_HINTS,
  ROLE_LABELS,
  type AccountAction,
} from "@/lib/admin-users"
import type { AdminUser, ApiError } from "@/lib/api/client"
import type { Role } from "@/lib/auth/roles"

/** What the admin asked to do, waiting for "are you sure?". */
export type ActionTarget =
  { user: AdminUser; action: AccountAction } | { user: AdminUser; action: "role"; role: Role }

type Copy = { title: string; body: string; confirm: string; done: string; danger?: boolean }

/** Each dialog names the person and says what will happen (guide ch. 4). */
function copyFor(target: ActionTarget): Copy {
  const name = personName(target.user)
  const who = target.user.display_name || target.user.username
  switch (target.action) {
    case "invite":
      return {
        title: `Create a new invite link for ${name}?`,
        body: `Earlier invite links for ${who} stop working. The new link is emailed when email is set up, and shown to you once.`,
        confirm: "Create invite link",
        done: "Invite link created",
      }
    case "password-reset":
      return {
        title: `Send ${name} a password reset link?`,
        body: `${who} chooses a new password with it. The link works once and expires in 30 minutes; earlier reset links stop working. You never see or set the password.`,
        confirm: "Send reset link",
        done: "Reset link created",
      }
    case "unlock":
      return {
        title: `Unlock ${name}?`,
        body: `The failed sign-in count is cleared, and ${who} can sign in again at once.`,
        confirm: "Unlock",
        done: "Account unlocked",
      }
    case "sign-out":
      return {
        title: `Sign ${name} out everywhere?`,
        body: `${who} will be signed out on every device at their next click. The account stays active, so they can sign in again.`,
        confirm: "Sign out everywhere",
        done: "Signed out everywhere",
      }
    case "disable":
      return {
        title: `Disable ${name}?`,
        body: `${who} is signed out on every device and cannot sign in until an admin enables the account again. Their cases and approvals stay as they are.`,
        confirm: "Disable account",
        done: "Account disabled",
        danger: true,
      }
    case "enable":
      return {
        title: `Enable ${name}?`,
        body: `${who} can sign in again with their current password.`,
        confirm: "Enable account",
        done: "Account enabled",
      }
    case "role":
      return {
        title: `Make ${name} ${articled(ROLE_LABELS[target.role])}?`,
        body: `${ROLE_HINTS[target.role]} ${who} is signed out on every device and signs in again with the new role.`,
        confirm: "Change role",
        done: "Role changed",
      }
    case "delete":
      return { title: "", body: "", confirm: "Delete account", done: "Account deleted" }
  }
}

function articled(word: string): string {
  return /^[AEIOU]/.test(word) ? `an ${word.toLowerCase()}` : `a ${word.toLowerCase()}`
}

/** The server's refusal in plain words (last admin, own account, status, ...). */
export function Refusal({ error }: { error: ApiError | null }) {
  if (!error) return null
  return (
    <div
      role="alert"
      className="flex gap-2 rounded-lg border border-destructive/30 bg-destructive-muted p-3 text-sm"
    >
      <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
      <span>
        <span className="font-medium">{refusalTitle(error.code)}</span> {error.message}
      </span>
    </div>
  )
}

/**
 * The confirm dialog for one account action, the typed-username dialog for Delete, and the
 * one-time link dialog after an invite or reset link. The parent sets `target` (from a row
 * menu or the user page) and clears it in onClose. A refusal keeps the dialog open with the
 * server's reason; success closes it with a toast.
 */
export function AccountActionDialogs({
  target,
  onClose,
}: {
  target: ActionTarget | null
  onClose: () => void
}) {
  const action = useUserAction()
  const role = useChangeRole()
  const remove = useDeleteUser()
  const [link, setLink] = useState<OneTimeLink | null>(null)

  const close = () => {
    action.reset()
    role.reset()
    remove.reset()
    onClose()
  }

  const confirm = () => {
    if (!target) return
    const copy = copyFor(target)
    const userId = target.user.id
    if (target.action === "role") {
      role.mutate(
        { userId, role: target.role },
        {
          onSuccess: () => {
            toast.success(copy.done)
            close()
          },
        }
      )
      return
    }
    if (target.action === "delete") return
    action.mutate(
      { userId, action: target.action as UserAction },
      {
        onSuccess: (result) => {
          if (isLinkResult(result)) {
            const url = result.invite_url ?? result.reset_url
            if (url) {
              setLink({
                kind: result.invite_url ? "invite" : "reset",
                url,
                emailSent: result.email_sent,
                name: personName(result.user),
                firstName: result.user.display_name || result.user.username,
                expiresAt: result.invite_url ? result.user.invite_expires_at : null,
              })
            }
          } else {
            toast.success(copy.done)
          }
          close()
        },
      }
    )
  }

  const deleting = target?.action === "delete" ? target.user : null
  const confirming = target && target.action !== "delete" ? target : null
  const pending = action.isPending || role.isPending
  const error = target?.action === "role" ? role.error : action.error

  return (
    <>
      <ConfirmDialog
        target={confirming}
        pending={pending}
        error={error}
        onConfirm={confirm}
        onCancel={close}
      />
      <DeleteUserDialog
        key={deleting?.id ?? "closed"}
        user={deleting}
        pending={remove.isPending}
        error={remove.error}
        onConfirm={(confirmUsername) => {
          if (!deleting) return
          remove.mutate(
            { userId: deleting.id, confirmUsername },
            {
              onSuccess: () => {
                toast.success("Account deleted")
                close()
              },
            }
          )
        }}
        onCancel={close}
      />
      <OneTimeLinkDialog link={link} onClose={() => setLink(null)} />
    </>
  )
}

function ConfirmDialog({
  target,
  pending,
  error,
  onConfirm,
  onCancel,
}: {
  target: ActionTarget | null
  pending: boolean
  error: ApiError | null
  onConfirm: () => void
  onCancel: () => void
}) {
  const copy = target ? copyFor(target) : null
  return (
    <Dialog open={!!target} onOpenChange={(open) => !open && onCancel()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{copy?.title}</DialogTitle>
          <DialogDescription>{copy?.body}</DialogDescription>
        </DialogHeader>
        <Refusal error={error} />
        <DialogFooter>
          <DialogClose asChild>
            <Button type="button" variant="outline">
              Cancel
            </Button>
          </DialogClose>
          <Button
            type="button"
            variant={copy?.danger ? "destructive" : "default"}
            onClick={onConfirm}
            disabled={pending}
          >
            {pending ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
            {copy?.confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/**
 * Delete (guide ch. 5): says what happens and what stays, points to Disable as the
 * reversible choice, and enables the red button only once the username is typed exactly.
 */
export function DeleteUserDialog({
  user,
  pending,
  error,
  onConfirm,
  onCancel,
}: {
  user: AdminUser | null
  pending: boolean
  error: ApiError | null
  onConfirm: (confirmUsername: string) => void
  onCancel: () => void
}) {
  const inputId = useId()
  const [typed, setTyped] = useState("")
  const matches = !!user && typed === user.username
  const cancel = () => {
    setTyped("")
    onCancel()
  }
  return (
    <Dialog open={!!user} onOpenChange={(open) => !open && cancel()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Delete {user ? personName(user) : ""}&apos;s account?</DialogTitle>
          <DialogDescription asChild>
            <div className="flex flex-col gap-2">
              <p>They are signed out everywhere and can never sign in again.</p>
              <p>
                Their approvals stay on record under &ldquo;{user?.username} (account
                closed)&rdquo;. Their email address is removed. This cannot be undone.
              </p>
              {user?.status === "active" ? (
                <p>To block them for a while, use Disable instead.</p>
              ) : null}
            </div>
          </DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (matches) onConfirm(typed)
          }}
        >
          <div className="flex flex-col gap-2">
            <label htmlFor={inputId} className="text-sm font-medium">
              Type <span className="font-semibold">{user?.username}</span> to confirm
            </label>
            <Input
              id={inputId}
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              autoComplete="off"
              autoCapitalize="none"
              spellCheck={false}
            />
          </div>
          <Refusal error={error} />
          <DialogFooter>
            <DialogClose asChild>
              <Button type="button" variant="outline">
                Cancel
              </Button>
            </DialogClose>
            <Button
              type="submit"
              disabled={!matches || pending}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90 focus-visible:ring-destructive/40"
            >
              {pending ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
              Delete account
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
