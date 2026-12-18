"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { LoaderCircleIcon, UserPlusIcon } from "lucide-react"
import { useState } from "react"
import { useForm, useWatch } from "react-hook-form"

import { Refusal } from "@/components/features/AccountActionDialogs"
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
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { useInviteUser } from "@/hooks/use-admin"
import { personName, ROLE_HINTS, ROLE_LABELS } from "@/lib/admin-users"
import { ROLES } from "@/lib/auth/roles"
import { inviteSchema, type InviteValues } from "@/lib/invite-schema"

const EMPTY: InviteValues = { display_name: "", username: "", email: "", role: "reviewer" }

export const SELECT_CLASS =
  "h-9 w-full rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive dark:bg-input/30"

/**
 * "Invite user" (guide ch. 4 and 6): name, username (cannot change later), email and role.
 * After the invite the one-time link is shown once, with whether the email was sent.
 * "This username is taken" and "email already used" appear under their fields.
 */
export function InviteUserDialog() {
  const [open, setOpen] = useState(false)
  const [link, setLink] = useState<OneTimeLink | null>(null)
  const invite = useInviteUser()
  const form = useForm<InviteValues>({ resolver: zodResolver(inviteSchema), defaultValues: EMPTY })
  const { errors } = form.formState
  const role = useWatch({ control: form.control, name: "role" })

  const close = () => {
    setOpen(false)
    invite.reset()
    form.reset(EMPTY)
  }

  const submit = form.handleSubmit((values) => {
    invite.mutate(values, {
      onSuccess: (result) => {
        if (result.invite_url) {
          setLink({
            kind: "invite",
            url: result.invite_url,
            emailSent: result.email_sent,
            name: personName(result.user),
            firstName: result.user.display_name || result.user.username,
            expiresAt: result.user.invite_expires_at,
          })
        }
        close()
      },
      onError: (error) => {
        if (error.code === "username_taken") {
          form.setError("username", { message: "This username is taken. Choose another." })
        } else if (error.code === "email_taken") {
          form.setError("email", { message: "Another account uses this email address." })
        }
      },
    })
  })

  const fieldError = invite.error?.code === "username_taken" || invite.error?.code === "email_taken"

  return (
    <>
      <Button type="button" onClick={() => setOpen(true)}>
        <UserPlusIcon aria-hidden data-icon="inline-start" />
        Invite user
      </Button>
      <Dialog open={open} onOpenChange={(o) => (o ? setOpen(true) : close())}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Invite a user</DialogTitle>
            <DialogDescription>
              They get a one-time link to choose a password. Nobody, you included, ever sees it.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={(e) => void submit(e)} noValidate className="flex flex-col gap-4">
            <FieldGroup>
              <Field data-invalid={!!errors.display_name}>
                <FieldLabel htmlFor="invite-name">Display name</FieldLabel>
                <Input
                  id="invite-name"
                  autoComplete="off"
                  aria-invalid={!!errors.display_name}
                  {...form.register("display_name")}
                />
                <FieldError errors={[errors.display_name]} />
              </Field>
              <Field data-invalid={!!errors.username}>
                <FieldLabel htmlFor="invite-username">Username</FieldLabel>
                <Input
                  id="invite-username"
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  aria-invalid={!!errors.username}
                  aria-describedby="invite-username-hint"
                  {...form.register("username")}
                />
                <FieldDescription id="invite-username-hint">
                  Cannot be changed later. Shown on every approval they make.
                </FieldDescription>
                <FieldError errors={[errors.username]} />
              </Field>
              <Field data-invalid={!!errors.email}>
                <FieldLabel htmlFor="invite-email">Email</FieldLabel>
                <Input
                  id="invite-email"
                  type="email"
                  autoComplete="off"
                  spellCheck={false}
                  aria-invalid={!!errors.email}
                  {...form.register("email")}
                />
                <FieldError errors={[errors.email]} />
              </Field>
              <Field>
                <FieldLabel htmlFor="invite-role">Role</FieldLabel>
                <select
                  id="invite-role"
                  className={SELECT_CLASS}
                  aria-describedby="invite-role-hint"
                  {...form.register("role")}
                >
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {ROLE_LABELS[r]}
                    </option>
                  ))}
                </select>
                <FieldDescription id="invite-role-hint">{ROLE_HINTS[role]}</FieldDescription>
              </Field>
            </FieldGroup>
            {fieldError ? null : <Refusal error={invite.error} />}
            <DialogFooter>
              <DialogClose asChild>
                <Button type="button" variant="outline">
                  Cancel
                </Button>
              </DialogClose>
              <Button type="submit" disabled={invite.isPending}>
                {invite.isPending ? (
                  <LoaderCircleIcon aria-hidden className="animate-spin" />
                ) : null}
                Send invite
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      <OneTimeLinkDialog link={link} onClose={() => setLink(null)} />
    </>
  )
}
