import type { AuditEvent } from "@/lib/api/client"

/** Audit actions in words (src/priorauth/storage/accounts.py and api/routes/_audit.py).
 * The audit log screen (ACC-14) can reuse these. */
export const AUDIT_ACTION_LABELS: Record<string, string> = {
  "auth.login_succeeded": "Signed in",
  "auth.login_failed": "Sign-in failed",
  "auth.locked": "Locked after failed sign-ins",
  "auth.password_changed": "Password changed",
  "auth.password_reset_requested": "Reset link sent",
  "auth.password_reset_completed": "Password reset",
  "auth.session_revoked": "Signed out everywhere",
  "case.created": "Created case",
  "case.run_started": "Started preparation",
  "case.decided": "Decided case",
  "case.chat_asked": "Asked the reviewer chat",
  "case.packet_downloaded": "Downloaded packet",
  "user.created": "Account created",
  "user.imported": "Account imported",
  "user.invited": "Invited",
  "user.invite_resent": "New invite link",
  "user.invite_accepted": "Accepted the invite",
  "user.role_changed": "Role changed",
  "user.disabled": "Disabled",
  "user.enabled": "Enabled",
  "user.unlocked": "Unlocked",
  "user.deleted": "Account deleted",
  "user.profile_updated": "Profile updated",
}

export function auditActionLabel(action: string): string {
  return AUDIT_ACTION_LABELS[action] ?? action.replace(/[._]/g, " ")
}

/** One line for the user page's recent activity, e.g. "Decided case case_7cba…" or
 * "Role changed by admin1". `userId` is the person the page is about. */
export function activityLine(event: AuditEvent, userId: string): string {
  const label = auditActionLabel(event.action)
  if (event.target_type === "case" && event.target_label) return `${label} ${event.target_label}`
  if (event.actor_id && event.actor_id !== userId && event.actor_username) {
    return `${label} by ${event.actor_username}`
  }
  return label
}
