import { Skeleton } from "@/components/ui/skeleton"

/** Placeholder while the session and the page load: same frame, no layout shift. */
export function ShellSkeleton() {
  return (
    <div className="flex min-h-svh" aria-busy="true" aria-label="Loading">
      <div className="hidden w-60 shrink-0 border-r bg-sidebar lg:block" />
      <div className="flex flex-1 flex-col">
        <div className="flex h-14 items-center gap-3 border-b px-4 md:px-6">
          <Skeleton className="h-9 w-full max-w-md" />
        </div>
        <div className="flex flex-col gap-4 px-4 py-6 md:px-8 md:py-8">
          <Skeleton className="h-8 w-40" />
          <Skeleton className="h-40 w-full max-w-6xl" />
        </div>
      </div>
    </div>
  )
}
