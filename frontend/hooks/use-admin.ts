"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import {
  api,
  ApiError,
  unwrap,
  type AdminUser,
  type AdminUserLink,
  type AdminUserList,
  type AuditEvent,
  type AuditEventList,
  type InviteRequest,
} from "@/lib/api/client"
import type { AuditQuery } from "@/lib/audit-labels"
import type { operations } from "@/lib/api/schema"
import type { Role } from "@/lib/auth/roles"

/**
 * The admin area's data (Reviewer Accounts Guide ch. 4): TanStack Query over the /api proxy,
 * like hooks/use-cases.ts. FastAPI checks users:read / users:manage / audit:read on every call;
 * nothing here decides who may do what. One-time invite and reset links come back only in
 * the mutation result and are never put in the query cache.
 */

export type AdminUserListParams = NonNullable<
  operations["list_admin_users_admin_users_get"]["parameters"]["query"]
>

export const adminKeys = {
  all: ["admin"] as const,
  users: () => [...adminKeys.all, "users"] as const,
  userList: (params: AdminUserListParams) => [...adminKeys.users(), "list", params] as const,
  user: (userId: string) => [...adminKeys.users(), "detail", userId] as const,
  // Under users(): every change to a person refreshes their activity too.
  activity: (userId: string) => [...adminKeys.users(), "activity", userId] as const,
  audit: (query: AuditQuery) => [...adminKeys.all, "audit", query] as const,
}

/** GET /admin/users: one page of people (search q, role, statuses, sort, offset, limit). */
export function useAdminUsers(params: AdminUserListParams) {
  return useQuery<AdminUserList, ApiError>({
    queryKey: adminKeys.userList(params),
    placeholderData: (previous) => previous, // keep the rows while the next page loads
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/admin/users", { params: { query: params }, signal })),
  })
}

/** GET /admin/users/{id}. Disabled until there is an id. */
export function useAdminUser(userId: string | null | undefined) {
  return useQuery<AdminUser, ApiError>({
    queryKey: adminKeys.user(userId ?? ""),
    enabled: !!userId,
    queryFn: async ({ signal }) =>
      unwrap(
        await api.GET("/admin/users/{user_id}", { params: { path: { user_id: userId! } }, signal })
      ),
  })
}

export const ACTIVITY_LIMIT = 5

/** The person's latest audit events: what they did (actor) and what admins did to their
 * account (target), newest first. Needs audit:read (admins). */
export function useUserActivity(userId: string) {
  return useQuery<AuditEvent[], ApiError>({
    queryKey: adminKeys.activity(userId),
    queryFn: async ({ signal }) => {
      const query = { limit: ACTIVITY_LIMIT }
      const [mine, theirs] = await Promise.all([
        api.GET("/admin/audit", { params: { query: { ...query, actor: userId } }, signal }),
        api.GET("/admin/audit", { params: { query: { ...query, target: userId } }, signal }),
      ])
      const byId = new Map<number, AuditEvent>()
      for (const e of [...unwrap(mine).items, ...unwrap(theirs).items]) byId.set(e.id, e)
      return [...byId.values()]
        .sort((a, b) => b.at.localeCompare(a.at) || b.id - a.id)
        .slice(0, ACTIVITY_LIMIT)
    },
  })
}

/** GET /admin/audit: one page of the audit log (filters, offset, limit), newest first. The
 * rows stay on screen while the next page loads. Needs audit:read (admins). */
export function useAuditLog(query: AuditQuery) {
  return useQuery<AuditEventList, ApiError>({
    queryKey: adminKeys.audit(query),
    placeholderData: (previous) => previous,
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/admin/audit", { params: { query }, signal })),
  })
}

/** Whatever changed a person: refresh the lists, their page and their activity. */
function useRefreshUsers() {
  const queryClient = useQueryClient()
  return (user?: AdminUser) => {
    if (user) queryClient.setQueryData(adminKeys.user(user.id), user)
    void queryClient.invalidateQueries({ queryKey: adminKeys.users() })
  }
}

/** POST /admin/users: invite. Resolves with the new user, the one-time invite_url and
 * whether the email was sent. */
export function useInviteUser() {
  const refresh = useRefreshUsers()
  return useMutation<AdminUserLink, ApiError, InviteRequest>({
    mutationFn: async (body) => unwrap(await api.POST("/admin/users", { body })),
    onSuccess: (result) => refresh(result.user),
  })
}

/** The account actions that need nothing but the user id. */
export type UserAction = "invite" | "disable" | "enable" | "unlock" | "password-reset" | "sign-out"

/** Actions whose answer carries a one-time link (invite_url or reset_url). */
export type LinkAction = Extract<UserAction, "invite" | "password-reset">

async function postAction(userId: string, action: UserAction): Promise<AdminUser | AdminUserLink> {
  const params = { params: { path: { user_id: userId } } }
  switch (action) {
    case "invite":
      return unwrap(await api.POST("/admin/users/{user_id}/invite", params))
    case "password-reset":
      return unwrap(await api.POST("/admin/users/{user_id}/password-reset", params))
    case "disable":
      return unwrap(await api.POST("/admin/users/{user_id}/disable", params))
    case "enable":
      return unwrap(await api.POST("/admin/users/{user_id}/enable", params))
    case "unlock":
      return unwrap(await api.POST("/admin/users/{user_id}/unlock", params))
    case "sign-out":
      return unwrap(await api.POST("/admin/users/{user_id}/sign-out", params))
  }
}

export function isLinkResult(result: AdminUser | AdminUserLink): result is AdminUserLink {
  return "user" in result
}

/**
 * POST /admin/users/{id}/{action}: new invite link, disable, enable, unlock, reset link,
 * sign out everywhere. Resolves with the updated user, or with {user, invite_url | reset_url,
 * email_sent} for the two link actions.
 */
export function useUserAction() {
  const refresh = useRefreshUsers()
  return useMutation<AdminUser | AdminUserLink, ApiError, { userId: string; action: UserAction }>({
    mutationFn: ({ userId, action }) => postAction(userId, action),
    onSuccess: (result) => refresh(isLinkResult(result) ? result.user : result),
  })
}

/** POST /admin/users/{id}/role. */
export function useChangeRole() {
  const refresh = useRefreshUsers()
  return useMutation<AdminUser, ApiError, { userId: string; role: Role }>({
    mutationFn: async ({ userId, role }) =>
      unwrap(
        await api.POST("/admin/users/{user_id}/role", {
          params: { path: { user_id: userId } },
          body: { role },
        })
      ),
    onSuccess: (user) => refresh(user),
  })
}

/** POST /admin/users/{id}/delete with the typed username (soft delete, cannot be undone). */
export function useDeleteUser() {
  const refresh = useRefreshUsers()
  return useMutation<AdminUser, ApiError, { userId: string; confirmUsername: string }>({
    mutationFn: async ({ userId, confirmUsername }) =>
      unwrap(
        await api.POST("/admin/users/{user_id}/delete", {
          params: { path: { user_id: userId } },
          body: { confirm_username: confirmUsername },
        })
      ),
    onSuccess: (user) => refresh(user),
  })
}
