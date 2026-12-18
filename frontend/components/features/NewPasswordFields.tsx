"use client"

import { CircleAlertIcon, CircleCheckIcon, CircleIcon } from "lucide-react"
import type { ReactNode } from "react"
import { type FieldPath, type UseFormReturn, useWatch } from "react-hook-form"
import { z } from "zod"

import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { PASSWORD_MIN_LENGTH, passwordHints } from "@/lib/auth/password-rules"
import { cn } from "@/lib/utils"

/**
 * The pieces shared by the public pages that set a password from an emailed link: /invite
 * (ACC-11) and /reset-password (ACC-12). The live hints are hints only: FastAPI decides, and it
 * also refuses common and breached passwords.
 */

/** The token is in the link's fragment (#t=...), which the browser never sends to a server:
 * it stays out of request logs and Referer headers. Never read it from the path or query. */
export function tokenFromHash(hash: string): string | null {
  const token = new URLSearchParams(hash.replace(/^#/, "")).get("t")
  return token ? token : null
}

/** Read the token from the address once, then take it out of the address bar and history. */
export function takeTokenFromLocation(): string | null {
  const token = tokenFromHash(window.location.hash)
  if (window.location.hash) {
    window.history.replaceState(null, "", window.location.pathname)
  }
  return token
}

export const newPasswordSchema = z
  .object({
    password: z.string().min(1, "Enter a password."),
    confirm: z.string().min(1, "Repeat the password."),
  })
  .refine((v) => v.password === v.confirm, {
    message: "The passwords do not match.",
    path: ["confirm"],
  })
export type NewPasswordValues = z.infer<typeof newPasswordSchema>

/** New password (with live rule hints) and Repeat password, for a react-hook-form form whose
 * values include password and confirm (My account adds the current password). */
export function NewPasswordFields<T extends NewPasswordValues>({
  form,
  username,
  displayName,
}: {
  form: UseFormReturn<T>
  username: string
  displayName: string
}) {
  const passwordName = "password" as FieldPath<T>
  const confirmName = "confirm" as FieldPath<T>
  const errors = form.formState.errors as Partial<
    Record<keyof NewPasswordValues, { message?: string }>
  >
  const password = String(useWatch({ control: form.control, name: passwordName }) ?? "")
  const hints = passwordHints(password, username, displayName)
  return (
    <>
      {/* Lets password managers save the new password under the right username. */}
      <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
      <Field data-invalid={!!errors.password}>
        <FieldLabel htmlFor="new-password">New password</FieldLabel>
        <Input
          id="new-password"
          type="password"
          autoComplete="new-password"
          aria-invalid={!!errors.password}
          aria-describedby="password-hint password-rules"
          {...form.register(passwordName)}
        />
        <FieldDescription id="password-hint">
          At least {PASSWORD_MIN_LENGTH} characters. A few unrelated words work well.
        </FieldDescription>
        <ul id="password-rules" aria-label="Password rules" className="flex flex-col gap-1">
          {hints.map((hint) => (
            <li
              key={hint.id}
              className={cn(
                "flex items-center gap-2 text-sm",
                hint.met ? "text-success" : "text-muted-foreground"
              )}
            >
              {hint.met ? (
                <CircleCheckIcon aria-hidden className="size-4 shrink-0" />
              ) : (
                <CircleIcon aria-hidden className="size-4 shrink-0" />
              )}
              <span>
                {hint.label}
                <span className="sr-only">{hint.met ? ": done" : ": not yet"}</span>
              </span>
            </li>
          ))}
        </ul>
        <FieldError errors={[errors.password]} />
      </Field>
      <Field data-invalid={!!errors.confirm}>
        <FieldLabel htmlFor="repeat-password">Repeat password</FieldLabel>
        <Input
          id="repeat-password"
          type="password"
          autoComplete="new-password"
          aria-invalid={!!errors.confirm}
          {...form.register(confirmName)}
        />
        <FieldError errors={[errors.confirm]} />
      </Field>
    </>
  )
}

/** An error on a public account page (role="alert"). */
export function ErrorNotice({ id, children }: { id?: string; children: ReactNode }) {
  return (
    <p
      id={id}
      role="alert"
      className="flex gap-2 rounded-md border border-destructive/30 bg-destructive-muted px-3 py-2 text-sm"
    >
      <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
      {children}
    </p>
  )
}
