"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { LoaderCircleIcon, RotateCwIcon } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useCallback, useEffect, useRef, useState } from "react"
import { useForm } from "react-hook-form"

import { checkResetLink, resetPassword } from "@/app/reset-password/actions"
import {
  ErrorNotice,
  NewPasswordFields,
  newPasswordSchema,
  type NewPasswordValues,
  takeTokenFromLocation,
} from "@/components/features/NewPasswordFields"
import { Button } from "@/components/ui/button"
import { FieldGroup } from "@/components/ui/field"
import { Skeleton } from "@/components/ui/skeleton"

export const INVALID_RESET = "This reset link is not valid any more."
export const RESET_UNAVAILABLE =
  "Resetting passwords is not available right now. Try again in a few minutes, or ask your administrator."
export const RESET_RATE_LIMITED =
  "Too many attempts from your network. Wait a minute and try again."

type Account = { username: string; displayName: string }
type View =
  | { kind: "checking" }
  | { kind: "valid"; account: Account; token: string }
  | { kind: "invalid" }
  | { kind: "unavailable"; message: string }

/** /reset-password#t=...: check the link, then let the person choose a new password. */
export function ResetPasswordForm() {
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
      const result = await checkResetLink(token)
      if (result.kind === "valid") {
        setView({
          kind: "valid",
          account: { username: result.username, displayName: result.displayName },
          token,
        })
      } else if (result.kind === "invalid") {
        setView({ kind: "invalid" })
      } else {
        setView({
          kind: "unavailable",
          message: result.kind === "rate_limited" ? RESET_RATE_LIMITED : RESET_UNAVAILABLE,
        })
      }
    } catch {
      setView({ kind: "unavailable", message: RESET_UNAVAILABLE })
    }
  }, [])

  useEffect(() => {
    if (tokenRef.current === null) tokenRef.current = takeTokenFromLocation()
    void check()
  }, [check])

  if (view.kind === "checking") return <ResetFormSkeleton />
  if (view.kind === "invalid") return <InvalidReset />
  if (view.kind === "unavailable") {
    return (
      <div className="flex flex-col gap-4">
        <ErrorNotice>{view.message}</ErrorNotice>
        <Button variant="outline" onClick={() => void check()} className="self-start">
          <RotateCwIcon aria-hidden />
          Try again
        </Button>
      </div>
    )
  }
  return (
    <NewPasswordForm
      account={view.account}
      token={view.token}
      onInvalid={() => setView({ kind: "invalid" })}
    />
  )
}

function NewPasswordForm({
  account,
  token,
  onInvalid,
}: {
  account: Account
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
      result = await resetPassword(token, values.password)
    } catch {
      setFormError(RESET_UNAVAILABLE)
      return
    }
    if (result.kind === "accepted") {
      // Next.js keeps a left page mounted (hidden) for back navigation: drop the password now.
      form.reset()
      const params = new URLSearchParams({ username: account.username, reason: "changed" })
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
    setFormError(result.kind === "rate_limited" ? RESET_RATE_LIMITED : RESET_UNAVAILABLE)
  })

  return (
    <form onSubmit={onSubmit} noValidate aria-describedby={formError ? "reset-error" : undefined}>
      <FieldGroup>
        <p>
          Choose a new password for{" "}
          <span className="font-mono font-medium">{account.username}</span>. Every device signed in
          to this account will be signed out.
        </p>
        {formError ? <ErrorNotice id="reset-error">{formError}</ErrorNotice> : null}
        <NewPasswordFields
          form={form}
          username={account.username}
          displayName={account.displayName}
        />
        <Button type="submit" size="lg" disabled={isSubmitting} className="w-full">
          {isSubmitting ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
          {isSubmitting ? "Saving…" : "Set new password"}
        </Button>
      </FieldGroup>
    </form>
  )
}

function InvalidReset() {
  return (
    <div className="flex flex-col gap-4">
      <ErrorNotice>
        <span>
          <span className="font-medium">{INVALID_RESET}</span> Each link works once, for 30 minutes,
          and only the newest one works. Ask for a new link.
        </span>
      </ErrorNotice>
      <div className="flex flex-wrap gap-2">
        <Button asChild>
          <Link href="/forgot-password">Ask for a new link</Link>
        </Button>
        <Button asChild variant="outline">
          <Link href="/login">Go to sign in</Link>
        </Button>
      </div>
    </div>
  )
}

function ResetFormSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-busy aria-label="Checking your reset link">
      <span className="sr-only">Checking your reset link…</span>
      <Skeleton className="h-5" />
      <Skeleton className="h-14" />
      <Skeleton className="h-14" />
      <Skeleton className="h-10" />
    </div>
  )
}
