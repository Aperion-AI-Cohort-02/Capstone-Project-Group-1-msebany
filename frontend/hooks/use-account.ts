"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import {
  api,
  ApiError,
  unwrap,
  type Me,
  type PasswordChangeRequest,
  type ProfileRequest,
} from "@/lib/api/client"

/**
 * My account's data (Reviewer Accounts Guide ch. 10): GET /me and the three POST /me/* calls,
 * through the /api proxy like hooks/use-admin.ts. FastAPI acts only on the signed-in person
 * (account:self); nothing here sends a user id. Passwords travel in the mutation body only and
 * are never put in the query cache.
 */

export const accountKeys = {
  me: ["me"] as const,
}

/** GET /me: the signed-in person's own account. */
export function useMe() {
  return useQuery<Me, ApiError>({
    queryKey: accountKeys.me,
    queryFn: async ({ signal }) => unwrap(await api.GET("/me", { signal })),
  })
}

/** POST /me/profile: change the display name (trimmed by the server too). */
export function useUpdateProfile() {
  const client = useQueryClient()
  return useMutation<Me, ApiError, ProfileRequest>({
    mutationFn: async (body) => unwrap(await api.POST("/me/profile", { body })),
    onSuccess: (me) => client.setQueryData(accountKeys.me, me),
  })
}

/** POST /me/password: on success every session ends, this one too (sign in again). */
export function useChangePassword() {
  return useMutation<void, ApiError, PasswordChangeRequest>({
    mutationFn: async (body) => {
      unwrap(await api.POST("/me/password", { body }))
    },
  })
}

/** POST /me/sign-out-everywhere: ends every session of mine, this one too. */
export function useSignOutEverywhere() {
  return useMutation<void, ApiError, void>({
    mutationFn: async () => {
      unwrap(await api.POST("/me/sign-out-everywhere"))
    },
  })
}
