import { cookies } from "next/headers"
import { redirect } from "next/navigation"
import { connection } from "next/server"
import type { CSSProperties, ReactNode } from "react"

import { auth } from "@/auth"
import { AppFooter } from "@/components/features/AppFooter"
import { AppSidebar } from "@/components/features/AppSidebar"
import { SessionRoleProvider } from "@/components/features/SessionRoleProvider"
import { TopBar } from "@/components/features/TopBar"
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"

const SIDEBAR_STYLE = { "--sidebar-width": "15rem" } as CSSProperties

/** Signed-in frame: sidebar, top bar, page, footer note. Reads the session and the
 * sidebar_state cookie, so it renders per request (inside the layout's Suspense). */
export async function AppShell({ children }: { children: ReactNode }) {
  // Wait for the request first: Auth.js calls crypto.getRandomValues(), which Cache
  // Components does not allow while prerendering.
  await connection()
  const cookieStore = await cookies()
  const sidebarOpen = cookieStore.get("sidebar_state")?.value !== "false"
  const session = await auth()
  if (!session?.user) redirect("/login")
  const name = session.user.name ?? "Reviewer"
  const person = { id: session.user.id, username: name, role: session.user.role }

  return (
    <SessionRoleProvider person={person}>
      <SidebarProvider defaultOpen={sidebarOpen} style={SIDEBAR_STYLE}>
        <a
          href="#main"
          className="sr-only z-50 rounded-md bg-background px-3 py-2 focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:ring-2 focus:ring-ring"
        >
          Skip to content
        </a>
        <AppSidebar />
        <SidebarInset className="min-w-0">
          <TopBar userName={name} />
          <main id="main" tabIndex={-1} className="flex-1 px-4 py-6 outline-none md:px-8 md:py-8">
            <div className="mx-auto w-full max-w-6xl">{children}</div>
          </main>
          <AppFooter className="border-t px-4 py-3 md:px-8" />
        </SidebarInset>
      </SidebarProvider>
    </SessionRoleProvider>
  )
}
