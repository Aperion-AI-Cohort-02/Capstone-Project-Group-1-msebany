/** Two capital letters for an avatar: "Dana Reviewer" -> "DR", "reviewer1" -> "RE". */
export function initials(name: string): string {
  const parts = name.split(/[\s._-]+/).filter(Boolean)
  const first = parts[0] ?? ""
  const second = parts[1] ?? ""
  const letters = second ? (first[0] ?? "") + (second[0] ?? "") : first.slice(0, 2)
  return letters.toUpperCase() || "?"
}
