"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { LoaderCircleIcon, RotateCwIcon } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useRef, useState } from "react"
import { useForm } from "react-hook-form"

import { acceptInvite, checkInvite } from "@/app/invite/actions"
import {
  ErrorNotice as Notice,
  NewPasswordFields,
  newPasswordSchema,
  type NewPasswordValues,
  takeTokenFromLocation,
} from "@/components/features/NewPasswordFields"
import { Button } from "@/components/ui/button"
import { FieldGroup } from "@/components/ui/field"
import { Skeleton } from "@/components/ui/skeleton"

export { tokenFromHash } from "@/components/features/NewPasswordFields"

export const INVALID_INVITE = "This invite link is not valid any more."
export const UNAVAILABLE =
  "Setting up accounts is not available right now. Try again in a few minutes, or ask your administrator."
export const RATE_LIMITED = "Too many attempts from your network. Wait a minute and try again."

type Invitee = { username: string; displayName: string }
type View =
  | { kind: "checking" }
  | { kind: "valid"; invitee: Invitee; token: string }
  | { kind: "invalid" }
  | { kind: "unavailable"; message: string }

export function InviteForm() {
  const tokenRef = useRef<string | null>(null)
  const [view, setView] = useState<View>({ kind: "checking" })

  const check = useCallback(async () => {
    const token = tokenRef.current
    if (!token) {
      setView({ kind: "invalid" })
      return
    }
    setView({ kind: "checking" })
    try {
      const result = await checkInvite(token)
      if (result.kind === "valid") {
        setView({
          kind: "valid",
          invitee: { username: result.username, displayName: result.displayName },
          token,
        })
      } else if (result.kind === "invalid") {
        setView({ kind: "invalid" })
      } else {
        setView({
          kind: "unavailable",
          message: result.kind === "rate_limited" ? RATE_LIMITED : UNAVAILABLE,
        })
      }
    } catch {
      setView({ kind: "unavailable", message: UNAVAILABLE })
    }
  }, [])

  useEffect(() => {
    if (tokenRef.current === null) {
      tokenRef.current = takeTokenFromLocation()
    }
    void check()
  }, [check])

  if (view.kind === "checking") return <InviteFormSkeleton />
  if (view.kind === "invalid") return <InvalidInvite />
  if (view.kind === "unavailable") {
    return (
      <div className="flex flex-col gap-4">
        <Notice>{view.message}</Notice>
        <Button variant="outline" onClick={() => void check()} className="self-start">
          <RotateCwIcon aria-hidden />
          Try again
        </Button>
      </div>
    )
  }
  return (
    <SetPasswordForm
      invitee={view.invitee}
      token={view.token}
      onInvalid={() => setView({ kind: "invalid" })}
    />
  )
}

function SetPasswordForm({
  invitee,
  token,
  onInvalid,
}: {
  invitee: Invitee
  token: string
  onInvalid: () => void
}) {
  const router = useRouter()
  const [formError, setFormError] = useState<string | null>(null)
  const form = useForm<NewPasswordValues>({
    resolver: zodResolver(newPasswordSchema),
    defaultValues: { password: "", confirm: "" },
  })
  const { isSubmitting } = form.formState

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null)
    let result
    try {
      result = await acceptInvite(token, values.password)
    } catch {
      setFormError(UNAVAILABLE)
      return
    }
    if (result.kind === "accepted") {
      // Next.js keeps a left page mounted (hidden) for back navigation: drop the password now.
      form.reset()
      const params = new URLSearchParams({ username: invitee.username, reason: "ready" })
      router.replace(`/login?${params}`)
      return
    }
    if (result.kind === "invalid") {
      onInvalid()
      return
    }
    if (result.kind === "weak") {
      form.setValue("confirm", "")
      form.setError("password", { message: result.message }, { shouldFocus: true })
      return
    }
    setFormError(result.kind === "rate_limited" ? RATE_LIMITED : UNAVAILABLE)
  })

  return (
    <form onSubmit={onSubmit} noValidate aria-describedby={formError ? "invite-error" : undefined}>
      <FieldGroup>
        <p>
          Welcome, <span className="font-medium">{invitee.displayName}</span>. Your username is{" "}
          <span className="font-mono font-medium">{invitee.username}</span>.
        </p>
        {formError ? <Notice id="invite-error">{formError}</Notice> : null}
        <NewPasswordFields
          form={form}
          username={invitee.username}
          displayName={invitee.displayName}
        />
        <Button type="submit" size="lg" disabled={isSubmitting} className="w-full">
          {isSubmitting ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
          {isSubmitting ? "Creating account…" : "Create account"}
        </Button>
        <p className="text-sm text-muted-foreground">
          Link expired or already used? Ask your administrator for a new invite.
        </p>
      </FieldGroup>
    </form>
  )
}

function InvalidInvite() {
  return (
    <div className="flex flex-col gap-4">
      <Notice>
        <span>
          <span className="font-medium">{INVALID_INVITE}</span> Ask your administrator for a new
          invite. Each link works once, for a limited time.
        </span>
      </Notice>
      <Button asChild variant="outline" className="self-start">
        <Link href="/login">Go to sign in</Link>
      </Button>
    </div>
  )
}

export function InviteFormSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy aria-label="Checking your invite link">
      <span className="sr-only">Checking your invite link…</span>
      <Skeleton className="h-5" />
      <Skeleton className="h-14" />
      <Skeleton className="h-14" />
      <Skeleton className="h-10" />
    </div>
  )
}
