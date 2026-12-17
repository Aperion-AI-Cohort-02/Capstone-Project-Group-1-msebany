/**
 * Footnote markers for the letter preview: the same rule as the PDF
 * (agents/packet_pdf.py place_footnotes). Claim n (1-based, in packet order) gets a marker
 * right after its first occurrence in the letter that no earlier claim has taken. A claim
 * that is not in the letter text still has its footnote, listed in `unplaced`.
 */
export type LetterPart = { text: string } | { mark: number }

export function placeFootnotes(
  letter: string,
  claims: string[]
): { parts: LetterPart[]; unplaced: number[] } {
  const taken: [number, number][] = []
  const inserts: { at: number; n: number }[] = []
  const unplaced: number[] = []

  claims.forEach((claim, i) => {
    const n = i + 1
    let pos = 0
    let found = -1
    while (claim) {
      const at = letter.indexOf(claim, pos)
      if (at < 0) break
      const end = at + claim.length
      if (!taken.some(([a, b]) => a < end && at < b)) {
        found = at
        break
      }
      pos = at + 1
    }
    if (found < 0) {
      unplaced.push(n)
      return
    }
    taken.push([found, found + claim.length])
    inserts.push({ at: found + claim.length, n })
  })

  inserts.sort((x, y) => x.at - y.at || x.n - y.n)
  const parts: LetterPart[] = []
  let cursor = 0
  for (const { at, n } of inserts) {
    if (at > cursor) parts.push({ text: letter.slice(cursor, at) })
    parts.push({ mark: n })
    cursor = at
  }
  if (cursor < letter.length) parts.push({ text: letter.slice(cursor) })
  return { parts, unplaced }
}
