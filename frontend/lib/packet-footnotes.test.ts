import { describe, expect, it } from "vitest"

import { placeFootnotes, type LetterPart } from "./packet-footnotes"

const text = (parts: LetterPart[]) => parts.map((p) => ("text" in p ? p.text : "")).join("")
const marks = (parts: LetterPart[]) => parts.flatMap((p) => ("mark" in p ? [p.mark] : []))

describe("placeFootnotes", () => {
  it("marks each claim once, in text order, like the PDF", () => {
    const letter = "Hello.\n\nA is met. B is met. A is met.\n"
    const { parts, unplaced } = placeFootnotes(letter, [
      "A is met.",
      "A is met.",
      "C?",
      "B is met.",
    ])
    expect(marks(parts)).toEqual([1, 4, 2]) // the second "A" takes the second occurrence
    expect(unplaced).toEqual([3])
    expect(text(parts)).toBe(letter)
  })

  it("puts the marker right after the claim", () => {
    const { parts } = placeFootnotes("Coverage: active.\n", ["active."])
    expect(parts).toEqual([{ text: "Coverage: active." }, { mark: 1 }, { text: "\n" }])
  })

  it("leaves a letter without claims as one part", () => {
    expect(placeFootnotes("Hi", [])).toEqual({ parts: [{ text: "Hi" }], unplaced: [] })
    expect(placeFootnotes("Hi", [""]).unplaced).toEqual([1])
  })
})
