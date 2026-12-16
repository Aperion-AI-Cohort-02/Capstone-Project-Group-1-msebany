import { describe, expect, it } from "vitest"

import { sampleFromParam } from "./samples-param"

describe("sampleFromParam", () => {
  it.each([
    ["case_019", "case_019"],
    [["case_036", "case_001"], "case_036"],
    [undefined, undefined],
    ["", undefined],
    ["case_19", undefined],
    ["case_0190", undefined],
    ["../case_019", undefined],
    ["<script>", undefined],
  ])("%j → %j", (raw, expected) => {
    expect(sampleFromParam(raw as string | string[] | undefined)).toBe(expected)
  })
})
