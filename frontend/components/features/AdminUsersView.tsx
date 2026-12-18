"use client"

import {
  ArrowDownIcon,
  ArrowUpDownIcon,
  ArrowUpIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CircleAlertIcon,
  EllipsisIcon,
  SearchIcon,
  SearchXIcon,
  XIcon,
} from "lucide-react"
import Link from "next/link"
import { useEffect, useState } from "react"

import { AccountActionDialogs, type ActionTarget } from "@/components/features/AccountActionDialogs"
import { EmptyState } from "@/components/features/EmptyState"
import { useSessionPerson } from "@/components/features/SessionRoleProvider"
import { LockedChip, UserStatusChip } from "@/components/features/UserStatusChip"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useAdminUsers, type AdminUserListParams } from "@/hooks/use-admin"
import {
  availableActions,
  DEFAULT_STATUS_FILTER,
  inviteExpiry,
  ROLE_LABELS,
  STATUS_FILTERS,
  type AccountAction,
  type StatusFilter,
} from "@/lib/admin-users"
import type { AdminUser } from "@/lib/api/client"
import { ROLES, type Role } from "@/lib/auth/roles"
import { relativeTime } from "@/lib/case-list"
import { cn } from "@/lib/utils"

export const PAGE_SIZE = 25
const SEARCH_DEBOUNCE_MS = 300
const SELECT =
  "h-8 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
const LAST_SIGN_IN_CELL = "hidden md:table-cell"

type SortKey = NonNullable<AdminUserListParams["sort"]>
type Sort = { key: SortKey; order: "asc" | "desc" }

const MENU_LABELS: Record<AccountAction, string> = {
  invite: "New invite link…",
  "password-reset": "Send reset link…",
  unlock: "Unlock…",
  "sign-out": "Sign out everywhere…",
  disable: "Disable…",
  enable: "Enable…",
  delete: "Delete…",
}

/** The value of `value`, `delayMs` after it last changed. */
function useDebounced<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs)
    return () => clearTimeout(timer)
  }, [value, delayMs])
  return debounced
}

/**
 * The users list (guide ch. 4, /admin/users): search by name, username or email (debounced),
 * role and status filters, sortable columns, 25 a page, and a menu on each row. Deleted
 * accounts are hidden unless the status filter includes them.
 */
export function AdminUsersView({ now }: { now?: Date } = {}) {
  const me = useSessionPerson()
  const [search, setSearch] = useState("")
  const [role, setRole] = useState<Role | "">("")
  const [status, setStatus] = useState<StatusFilter>(DEFAULT_STATUS_FILTER)
  const [sort, setSort] = useState<Sort>({ key: "name", order: "asc" })
  const [offset, setOffset] = useState(0)
  const [target, setTarget] = useState<ActionTarget | null>(null)
  const q = useDebounced(search.trim(), SEARCH_DEBOUNCE_MS)

  // A new search or filter starts again at the first page.
  const [lastQ, setLastQ] = useState(q)
  if (q !== lastQ) {
    setLastQ(q)
    setOffset(0)
  }

  const params: AdminUserListParams = {
    q: q || undefined,
    role: role || undefined,
    status: [...STATUS_FILTERS[status].statuses],
    sort: sort.key,
    order: sort.order,
    offset,
    limit: PAGE_SIZE,
  }
  const list = useAdminUsers(params)
  const total = list.data?.total ?? 0
  const filtered = !!q || !!role || status !== DEFAULT_STATUS_FILTER
  const clear = () => {
    setSearch("")
    setRole("")
    setStatus(DEFAULT_STATUS_FILTER)
    setOffset(0)
  }
  const onSort = (key: SortKey) => {
    setSort((s) => ({ key, order: s.key === key && s.order === "asc" ? "desc" : "asc" }))
    setOffset(0)
  }

  return (
    <section aria-labelledby="users-heading" className="flex flex-col gap-4">
      <h2 id="users-heading" className="sr-only">
        User list
      </h2>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div role="group" aria-label="Find users" className="flex flex-wrap items-end gap-3">
          <div className="flex flex-col gap-1">
            <label htmlFor="user-search" className="text-xs font-medium text-muted-foreground">
              Search
            </label>
            <div className="relative">
              <SearchIcon
                aria-hidden
                className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                id="user-search"
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Name, username or email"
                autoComplete="off"
                maxLength={100}
                className="h-8 w-64 pl-8"
              />
            </div>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="user-role" className="text-xs font-medium text-muted-foreground">
              Role
            </label>
            <select
              id="user-role"
              className={SELECT}
              value={role}
              onChange={(e) => {
                setRole(e.target.value as Role | "")
                setOffset(0)
              }}
            >
              <option value="">All roles</option>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABELS[r]}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="user-status" className="text-xs font-medium text-muted-foreground">
              Status
            </label>
            <select
              id="user-status"
              className={SELECT}
              value={status}
              onChange={(e) => {
                setStatus(e.target.value as StatusFilter)
                setOffset(0)
              }}
            >
              {(Object.keys(STATUS_FILTERS) as StatusFilter[]).map((s) => (
                <option key={s} value={s}>
                  {STATUS_FILTERS[s].label}
                </option>
              ))}
            </select>
          </div>
          {filtered ? (
            <Button type="button" variant="ghost" onClick={clear}>
              <XIcon aria-hidden data-icon="inline-start" />
              Clear filters
            </Button>
          ) : null}
        </div>
        {list.data ? (
          <p className="text-sm text-muted-foreground" aria-live="polite">
            {total === 1 ? "1 user" : `${total} users`}
          </p>
        ) : null}
      </div>

      {list.isError ? (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted p-4 text-sm"
        >
          <p className="flex gap-2">
            <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
            <span className="flex flex-col gap-1">
              <span className="font-medium">Could not load the users.</span>
              <span>{list.error.message}</span>
              <span>Check your connection and that the service is running, then try again.</span>
            </span>
          </p>
          <div>
            <Button type="button" variant="outline" onClick={() => void list.refetch()}>
              Retry
            </Button>
          </div>
        </div>
      ) : list.data && total === 0 ? (
        <EmptyState
          icon={SearchXIcon}
          title="No users match"
          action={
            filtered ? (
              <Button type="button" variant="outline" onClick={clear}>
                Clear the filters
              </Button>
            ) : undefined
          }
        >
          {filtered
            ? "Try part of a name, username or email, or another role or status."
            : "Invite the first reviewer with Invite user."}
        </EmptyState>
      ) : (
        <div className="rounded-lg border bg-card">
          <Table aria-busy={list.isPending || undefined} aria-label="Users">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <SortHead label="Name" sortKey="name" sort={sort} onSort={onSort} />
                <SortHead label="Role" sortKey="role" sort={sort} onSort={onSort} />
                <SortHead label="Status" sortKey="status" sort={sort} onSort={onSort} />
                <SortHead
                  label="Last sign-in"
                  sortKey="last_login"
                  sort={sort}
                  onSort={onSort}
                  className={LAST_SIGN_IN_CELL}
                />
                <TableHead className="w-12 px-2">
                  <span className="sr-only">Actions</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {list.isPending
                ? Array.from({ length: 4 }, (_, i) => <SkeletonRow key={i} />)
                : list.data?.items.map((u) => (
                    <UserRow
                      key={u.id}
                      user={u}
                      isSelf={!!me?.id && me.id === u.id}
                      now={now}
                      onAction={(action) => setTarget({ user: u, action })}
                    />
                  ))}
            </TableBody>
          </Table>
        </div>
      )}

      {list.data && total > PAGE_SIZE ? (
        <nav aria-label="Pages" className="flex items-center justify-end gap-2 text-sm">
          <span className="mr-2 text-muted-foreground tabular-nums">
            Showing {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            <ChevronLeftIcon aria-hidden data-icon="inline-start" />
            Previous
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Next
            <ChevronRightIcon aria-hidden data-icon="inline-end" />
          </Button>
        </nav>
      ) : null}

      <AccountActionDialogs target={target} onClose={() => setTarget(null)} />
    </section>
  )
}

function SortHead({
  label,
  sortKey,
  sort,
  onSort,
  className,
}: {
  label: string
  sortKey: SortKey
  sort: Sort
  onSort: (key: SortKey) => void
  className?: string
}) {
  const sorted = sort.key !== sortKey ? "none" : sort.order === "asc" ? "ascending" : "descending"
  const Icon =
    sorted === "ascending" ? ArrowUpIcon : sorted === "descending" ? ArrowDownIcon : ArrowUpDownIcon
  return (
    <TableHead aria-sort={sorted} className={cn("px-2", className)}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={cn(
          "inline-flex h-8 items-center gap-1.5 rounded-md px-2 font-medium outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50",
          sorted === "none" ? "text-muted-foreground" : "text-foreground"
        )}
      >
        {label}
        <Icon
          aria-hidden
          className={cn("size-3.5", sorted === "none" && "text-muted-foreground/70")}
        />
        <span className="sr-only">
          {sorted === "none" ? ", sort" : `, sorted ${sorted}; change order`}
        </span>
      </button>
    </TableHead>
  )
}

function UserRow({
  user,
  isSelf,
  now,
  onAction,
}: {
  user: AdminUser
  isSelf: boolean
  now?: Date
  onAction: (action: AccountAction) => void
}) {
  const href = `/admin/users/${encodeURIComponent(user.id)}`
  const actions = availableActions(user, isSelf)
  const expiry = user.status === "invited" ? inviteExpiry(user.invite_expires_at, now) : null
  return (
    <TableRow>
      <TableCell className="px-4">
        <div className="flex flex-col">
          <Link
            href={href}
            className="w-fit rounded-sm font-medium text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            {user.display_name || user.username}
            {isSelf ? (
              <>
                {" "}
                <span className="text-muted-foreground">(you)</span>
              </>
            ) : null}
          </Link>
          <span className="text-xs text-muted-foreground">{user.username}</span>
        </div>
      </TableCell>
      <TableCell className="px-4">{ROLE_LABELS[user.role]}</TableCell>
      <TableCell className="px-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <UserStatusChip status={user.status} />
          {user.locked ? <LockedChip /> : null}
          {expiry ? <span className="text-xs text-muted-foreground">{expiry}</span> : null}
        </div>
      </TableCell>
      <TableCell className={cn("px-4 whitespace-nowrap text-muted-foreground", LAST_SIGN_IN_CELL)}>
        {user.last_login_at ? (
          <time dateTime={user.last_login_at} title={new Date(user.last_login_at).toLocaleString()}>
            {relativeTime(new Date(user.last_login_at), now)}
          </time>
        ) : (
          "Never"
        )}
      </TableCell>
      <TableCell className="px-2">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button type="button" variant="ghost" size="icon" className="size-8">
              <EllipsisIcon aria-hidden />
              <span className="sr-only">Actions for {user.display_name || user.username}</span>
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="min-w-48">
            <DropdownMenuItem asChild>
              <Link href={href}>Open</Link>
            </DropdownMenuItem>
            {actions.length > 0 ? <DropdownMenuSeparator /> : null}
            {actions.map((action) => (
              <DropdownMenuItem
                key={action}
                variant={action === "delete" ? "destructive" : "default"}
                onSelect={() => onAction(action)}
              >
                {MENU_LABELS[action]}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      </TableCell>
    </TableRow>
  )
}

function SkeletonRow() {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell className="px-4">
        <Skeleton className="h-4 w-32" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-16" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-6 w-20" />
      </TableCell>
      <TableCell className={cn("px-4", LAST_SIGN_IN_CELL)}>
        <Skeleton className="h-4 w-20" />
      </TableCell>
      <TableCell className="px-2">
        <Skeleton className="size-8" />
      </TableCell>
    </TableRow>
  )
}
