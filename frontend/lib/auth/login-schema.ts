import { z } from "zod"

/** Shared by the login form (browser) and the Credentials provider (server). */
export const loginSchema = z.object({
  username: z.string().trim().min(1, "Enter your username.").max(64, "Use at most 64 characters."),
  password: z.string().min(1, "Enter your password.").max(200, "Use at most 200 characters."),
})

export type LoginValues = z.infer<typeof loginSchema>
