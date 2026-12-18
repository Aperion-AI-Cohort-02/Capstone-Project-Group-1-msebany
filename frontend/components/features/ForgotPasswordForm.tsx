"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { ArrowLeftIcon, LoaderCircleIcon, MailCheckIcon } from "lucide-react"
import Link from "next/link"
import { useState } from "react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { requestPasswordReset } from "@/app/forgot-password/actions"
import { ErrorNotice } from "@/components/features/NewPasswordFields"
import { Button } from "@/components/ui/button"
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"

/** The one answer for every input: it must never say whether an account exists. */
export const FORGOT_SENT = "If an account matches, we sent a link. It works for 30 minutes."
export const FORGOT_UNAVAILABLE =
  "Password reset is not available right now. Try again in a few minutes, or ask your administrator."
export const FORGOT_RATE_LIMITED =
  "Too many requests from your network. Wait an hour and try again, or ask your administrator."
export const NO_EMAIL_HINT = "No email on your account? Ask your administrator."

const schema = z.object({
  usernameOrEmail: z
    .string()
    .trim()
    .min(1, "Enter your username or email.")
    .max(254, "This is too long for a username or email."),
})
type Values = z.infer<typeof schema>

export function ForgotPasswordForm() {
  const [sent, setSent] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { usernameOrEmail: "" },
  })
  const { errors, isSubmitting } = form.formState

  const onSubmit = form.handleSubmit(async (values) => {
    setFormError(null)
    let result
    try {
      result = await requestPasswordReset(values.usernameOrEmail)
    } catch {
      setFormError(FORGOT_UNAVAILABLE)
      return
    }
    if (result.kind === "sent") {
      setSent(true)
      return
    }
    setFormError(result.kind === "rate_limited" ? FORGOT_RATE_LIMITED : FORGOT_UNAVAILABLE)
  })

  if (sent) {
    return (
      <div className="flex flex-col gap-4">
        <p
          role="status"
          className="flex gap-2 rounded-md border border-info/30 bg-info-muted px-3 py-2 text-sm"
        >
          <MailCheckIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
          <span>
            <span className="font-medium">{FORGOT_SENT}</span> Check your inbox and spam folder.
            Only the newest link works.
          </span>
        </p>
        <p className="text-sm text-muted-foreground">{NO_EMAIL_HINT}</p>
        <Button asChild variant="outline" className="self-start">
          <Link href="/login">
            <ArrowLeftIcon aria-hidden />
            Back to sign in
          </Link>
        </Button>
      </div>
    )
  }

  return (
    <form onSubmit={onSubmit} noValidate aria-describedby={formError ? "forgot-error" : undefined}>
      <FieldGroup>
        {formError ? <ErrorNotice id="forgot-error">{formError}</ErrorNotice> : null}
        <Field data-invalid={!!errors.usernameOrEmail}>
          <FieldLabel htmlFor="username-or-email">Username or email</FieldLabel>
          <Input
            id="username-or-email"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            aria-invalid={!!errors.usernameOrEmail}
            {...form.register("usernameOrEmail")}
          />
          <FieldError errors={[errors.usernameOrEmail]} />
        </Field>
        <Button type="submit" size="lg" disabled={isSubmitting} className="w-full">
          {isSubmitting ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : null}
          {isSubmitting ? "Sending…" : "Send reset link"}
        </Button>
        <p className="text-sm text-muted-foreground">{NO_EMAIL_HINT}</p>
        <Link
          href="/login"
          className="self-start text-sm font-medium text-primary underline-offset-4 hover:underline"
        >
          Back to sign in
        </Link>
      </FieldGroup>
    </form>
  )
}
