"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { CircleAlertIcon, InfoIcon, LoaderCircleIcon } from "lucide-react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { useEffect, useState } from "react"
import { useForm } from "react-hook-form"

import { login } from "@/app/login/actions"
import { Button } from "@/components/ui/button"
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { loginSchema, type LoginValues } from "@/lib/auth/login-schema"

/** Shown after the app signed someone out because their session ended (revoked, disabled,
 * role or password changed): /login?reason=ended. */
export const SESSION_ENDED_MESSAGE = "Your session has ended. Please sign in again."

/** Shown after someone set their password from an invite link: /login?username=<u>&reason=ready. */
export const ACCOUNT_READY_MESSAGE = "Your account is ready. Sign in with your new password."

/** Shown after someone chose a new password from a reset link: /login?username=<u>&reason=changed.
 * Every other session of the account has ended. */
export const PASSWORD_CHANGED_MESSAGE = "Your password was changed. Sign in with your new password."

const NOTICES: Record<string, string> = {
  ended: SESSION_ENDED_MESSAGE,
  ready: ACCOUNT_READY_MESSAGE,
  changed: PASSWORD_CHANGED_MESSAGE,
}

export function LoginForm() {
  const searchParams = useSearchParams()
  const callbackUrl = searchParams.get("callbackUrl")
  const reason = searchParams.get("reason")
  const notice = reason && Object.hasOwn(NOTICES, reason) ? NOTICES[reason] : null
  const presetUsername = (searchParams.get("username") ?? "").slice(0, 64)
  const [formError, setFormError] = useState<string | null>(null)
  const form = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: presetUsername, password: "" },
  })
  const { setFocus } = form
  useEffect(() => {
    if (presetUsername) setFocus("password") // the username is filled in: type the password
  }, [presetUsername, setFocus])
  const { errors, isSubmitting } = form.formState

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null)
    const result = await login(values, callbackUrl)
    if (result?.error) {
      setFormError(result.error)
      form.setValue("password", "")
      form.setFocus("password")
    }
  })

  return (
    <form onSubmit={onSubmit} noValidate aria-describedby={formError ? "login-error" : undefined}>
      <FieldGroup>
        {notice && !formError ? (
          <p
            role="status"
            className="flex gap-2 rounded-md border border-info/30 bg-info-muted px-3 py-2 text-sm"
          >
            <InfoIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
            {notice}
          </p>
        ) : null}
        {formError ? (
          <p
            id="login-error"
            role="alert"
            className="flex gap-2 rounded-md border border-destructive/30 bg-destructive-muted px-3 py-2 text-sm"
          >
            <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
            {formError}
          </p>
        ) : null}
        <Field data-invalid={!!errors.username}>
          <FieldLabel htmlFor="username">Username</FieldLabel>
          <Input
            id="username"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            aria-invalid={!!errors.username}
            {...form.register("username")}
          />
          <FieldError errors={[errors.username]} />
        </Field>
        <Field data-invalid={!!errors.password}>
          <FieldLabel htmlFor="password">Password</FieldLabel>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            aria-invalid={!!errors.password}
            {...form.register("password")}
          />
          <FieldError errors={[errors.password]} />
        </Field>
        <Button type="submit" size="lg" disabled={isSubmitting} className="w-full">
          {isSubmitting ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
        <Link
          href="/forgot-password"
          className="self-center text-sm font-medium text-primary underline-offset-4 hover:underline"
        >
          Forgot password?
        </Link>
      </FieldGroup>
    </form>
  )
}
