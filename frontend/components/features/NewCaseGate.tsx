"use client"

import { ShieldXIcon } from "lucide-react"
import Link from "next/link"
import type { ReactNode } from "react"

import { EmptyState } from "@/components/features/EmptyState"
import { useCan } from "@/components/features/SessionRoleProvider"
import { Button } from "@/components/ui/button"

/** The New case screen for roles with cases:create; a short reason for the others (viewers).
 * A hint only: /api/uploads and POST /cases refuse them anyway. */
export function NewCaseGate({ children }: { children: ReactNode }) {
  if (useCan("cases:create")) return children
  return (
    <EmptyState
      icon={ShieldXIcon}
      title="Your role cannot create cases"
      action={
        <Button asChild variant="outline">
          <Link href="/">Back to cases</Link>
        </Button>
      }
    >
      You can read cases, packets and the evaluation. Ask an administrator if you need to add cases.
    </EmptyState>
  )
}
