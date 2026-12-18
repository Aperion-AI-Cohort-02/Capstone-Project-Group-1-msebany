import { describe, expect, it } from "vitest"

import {
  citationSpoken,
  citationText,
  displayFileName,
  reviewerLabel,
  riskFactorLabel,
  sameRef,
} from "@/lib/review-labels"

const docs = [
  {
    id: 1,
    name: "a1b2.jpg",
    original_name: "card.jpg",
    content_type: "image/jpeg",
    size: 10,
  },
]

describe("riskFactorLabel", () => {
  it.each([
    ["c6_unknown", "C6 unknown"],
    ["c2_not_met", "C2 not met"],
    ["n_scanned", "Scanned documents"],
    ["route_expedited", "Route: Expedited"],
    ["some_new_feature", "Some new feature"],
  ])("%s -> %s", (feature, label) => {
    expect(riskFactorLabel(feature)).toBe(label)
  })
})

describe("citations", () => {
  it("uses the uploaded name and page/line", () => {
    const ref = { file: "a1b2.jpg", page: 1, line: 4 }
    expect(displayFileName("a1b2.jpg", docs)).toBe("card.jpg")
    expect(citationText(ref, docs)).toBe("card.jpg p1 L4")
    expect(citationSpoken(ref, docs)).toBe("card.jpg, page 1, line 4")
  })

  it("falls back to the stored name and skips a missing page or line", () => {
    expect(citationText({ file: "order.pdf", page: 2 })).toBe("order.pdf p2")
    expect(citationText({ file: "order.pdf" })).toBe("order.pdf")
  })

  it("compares refs by file, page and line", () => {
    expect(sameRef({ file: "a", page: 1, line: 2 }, { file: "a", page: 1, line: 2 })).toBe(true)
    expect(sameRef({ file: "a", page: 1, line: 2 }, { file: "a", page: 1, line: 3 })).toBe(false)
    expect(sameRef(null, { file: "a" })).toBe(false)
  })
})

describe("reviewerLabel", () => {
  it("adds (account closed) only for a deleted account", () => {
    expect(reviewerLabel("reviewer1", true)).toBe("reviewer1 (account closed)")
    expect(reviewerLabel("reviewer1", false)).toBe("reviewer1")
    expect(reviewerLabel("reviewer1", undefined)).toBe("reviewer1")
  })
})
