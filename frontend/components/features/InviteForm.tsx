"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleIcon,
  LoaderCircleIcon,
  RotateCwIcon,
} from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react"
import { useForm, useWatch } from "react-hook-form"
import { z } from "zod"

import { acceptInvite, checkInvite } from "@/app/invite/actions"
import { Button } from "@/components/ui/button"
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { PASSWORD_MIN_LENGTH, passwordHints } from "@/lib/auth/password-rules"
import { cn } from "@/lib/utils"

export const INVALID_INVITE = "This invite link is not valid any more."
export const UNAVAILABLE =
  "Setting up accounts is not available right now. Try again in a few minutes, or ask your administrator."
export const RATE_LIMITED = "Too many attempts from your network. Wait a minute and try again."

/** The token is in the link's fragment (#t=...), which the browser never sends to a server:
 * it stays out of request logs and Referer headers. Never read it from the path or query. */
export function tokenFromHash(hash: string): string | null {
  const token = new URLSearchParams(hash.replace(/^#/, "")).get("t")
  return token ? token : null
}

const schema = z
  .object({
    password: z.string().min(1, "Enter a password."),
    confirm: z.string().min(1, "Repeat the password."),
  })
  .refine((v) => v.password === v.confirm, {
    message: "The passwords do not match.",
    path: ["confirm"],
  })
type Values = z.infer<typeof schema>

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
      tokenRef.current = tokenFromHash(window.location.hash)
      // Take the token out of the address bar and history once it is in memory.
      if (window.location.hash) {
        window.history.replaceState(null, "", window.location.pathname)
      }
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
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { password: "", confirm: "" },
  })
  const { errors, isSubmitting } = form.formState
  const password = useWatch({ control: form.control, name: "password" })
  const hints = passwordHints(password, invitee.username, invitee.displayName)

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
        {/* Lets password managers save the new password under the right username. */}
        <input
          type="text"
          name="username"
          autoComplete="username"
          value={invitee.username}
          readOnly
          hidden
        />
        <Field data-invalid={!!errors.password}>
          <FieldLabel htmlFor="new-password">New password</FieldLabel>
          <Input
            id="new-password"
            type="password"
            autoComplete="new-password"
            aria-invalid={!!errors.password}
            aria-describedby="password-hint password-rules"
            {...form.register("password")}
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
            {...form.register("confirm")}
          />
          <FieldError errors={[errors.confirm]} />
        </Field>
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

function Notice({ id, children }: { id?: string; children: ReactNode }) {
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
