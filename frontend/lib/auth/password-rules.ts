/**
 * The password rules from FastAPI's accounts/passwords.py, as live hints for forms that set a
 * password (/invite and /reset-password now, My account later). Hints only: the server decides, and it
 * also refuses common and breached passwords, which the browser cannot check.
 */

export const PASSWORD_MIN_LENGTH = 15 // decision D1; the backend's PASSWORD_MIN_LENGTH default
export const PASSWORD_MAX_LENGTH = 128
const MIN_NAME_PART = 3 // shorter username or name parts are not checked (as in the backend)

/** The reasons FastAPI gives with 422 weak_password. */
export type PasswordRule =
  "too_short" | "too_long" | "contains_username" | "contains_name" | "common" | "breached"

export type PasswordHint = { id: string; label: string; met: boolean }

function fold(value: string): string {
  return value.normalize("NFKC").toLocaleLowerCase()
}

function nameParts(displayName: string): string[] {
  return (fold(displayName).match(/[\p{L}\p{N}_]+/gu) ?? []).filter(
    (part) => part.length >= MIN_NAME_PART
  )
}

/** Characters as the backend counts them (code points after NFKC), not UTF-16 units. */
export function passwordLength(password: string): number {
  return [...password.normalize("NFKC")].length
}

export function passwordHints(
  password: string,
  username: string,
  displayName: string
): PasswordHint[] {
  const length = passwordLength(password)
  const folded = fold(password)
  const user = fold(username)
  const hasUsername = user.length >= MIN_NAME_PART && folded.includes(user)
  const hasName = nameParts(displayName).some((part) => folded.includes(part))
  return [
    {
      id: "length",
      label: `${PASSWORD_MIN_LENGTH} to ${PASSWORD_MAX_LENGTH} characters`,
      met: length >= PASSWORD_MIN_LENGTH && length <= PASSWORD_MAX_LENGTH,
    },
    {
      id: "personal",
      label: "Does not contain your username or name",
      met: password.length > 0 && !hasUsername && !hasName,
    },
  ]
}
