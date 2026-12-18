import { z } from "zod"

/** The invite form. Mirrors InviteRequest in src/priorauth/api/models.py (USERNAME_PATTERN,
 * EMAIL_PATTERN, lengths); the server checks it again. */
export const inviteSchema = z.object({
  display_name: z
    .string()
    .trim()
    .min(1, "Enter the person's name as colleagues know it.")
    .max(100, "Keep the name under 100 characters."),
  username: z
    .string()
    .trim()
    .min(1, "Choose a username.")
    .max(64, "Keep the username under 64 characters.")
    .regex(/^[A-Za-z0-9._-]+$/, "Use letters, digits, dots, dashes or underscores, no spaces."),
  email: z
    .string()
    .trim()
    .min(1, "Enter the email address the invite goes to.")
    .max(254, "This email address is too long.")
    .regex(/^[^@\s]+@[^@\s]+\.[^@\s]+$/, "Enter an email address like name@example.org."),
  role: z.enum(["admin", "reviewer", "viewer"]),
})

export type InviteValues = z.infer<typeof inviteSchema>
