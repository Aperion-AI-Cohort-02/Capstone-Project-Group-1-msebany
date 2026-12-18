import type { ReactNode } from "react"

import { AppFooter } from "@/components/features/AppFooter"
import { BrandMark } from "@/components/features/BrandMark"
import { PolicySpine } from "@/components/features/PolicySpine"
import { ThemeToggle } from "@/components/features/ThemeToggle"

/** The public pages' frame (sign in, accept invite): product panel left, the form right.
 * At 768 px and below the panel is hidden and the brand moves above the form. */
export function AuthLayout({
  title,
  description,
  children,
}: {
  title: string
  description: ReactNode
  children: ReactNode
}) {
  return (
    <div className="grid min-h-svh md:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <section
        aria-labelledby="product-heading"
        className="hidden flex-col justify-between gap-10 border-r border-sidebar-border bg-sidebar px-8 py-8 text-sidebar-foreground md:flex lg:px-14 lg:py-10"
      >
        <div className="flex items-center gap-3">
          <BrandMark />
          <span className="text-base font-semibold">PriorAuth Intelligence</span>
        </div>
        <div className="flex max-w-md flex-col gap-8">
          <div className="flex flex-col gap-3">
            <h2
              id="product-heading"
              className="text-xl font-semibold tracking-tight text-balance lg:text-2xl"
            >
              Lumbar spine MRI packets, checked against CRHP-RAD-014
            </h2>
            <p className="text-muted-foreground">
              Upload the clinic&apos;s documents. Get a readiness check with citations and a cover
              letter to approve.
            </p>
          </div>
          <PolicySpine />
        </div>
        <AppFooter />
      </section>

      <main className="flex flex-col px-6 py-6 sm:px-10">
        <div className="flex items-center justify-between md:justify-end">
          <span className="flex items-center gap-3 md:hidden">
            <BrandMark />
            <span className="text-base font-semibold">PriorAuth Intelligence</span>
          </span>
          <ThemeToggle />
        </div>
        <div className="flex flex-1 items-center justify-center py-10">
          <div className="flex w-full max-w-sm flex-col gap-6">
            <div className="flex flex-col gap-1.5">
              <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
              <p className="text-muted-foreground">{description}</p>
            </div>
            {children}
          </div>
        </div>
        <AppFooter className="md:hidden" />
      </main>
    </div>
  )
}
