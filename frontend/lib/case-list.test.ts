import { describe, expect, it } from "vitest"

import {
  ariaSort,
  isFiltered,
  listParamsFromSearch,
  nextSort,
  relativeTime,
  withParams,
} from "@/lib/case-list"

const sp = (s: string) => new URLSearchParams(s)

describe("listParamsFromSearch", () => {
  it("reads known filters, sort and page", () => {
    expect(
      listParamsFromSearch(
        sp("status=awaiting_approval&route=expedited&risk=high&sort=risk&order=asc&page=3&q=026")
      )
    ).toEqual({
      status: "awaiting_approval",
      route: "expedited",
      risk: "high",
      sort: "risk",
      order: "asc",
      page: 3,
      q: "026",
    })
  })

  it("drops unknown values and defaults instead of sending them", () => {
    expect(
      listParamsFromSearch(
        sp("status=bogus&route=x&risk=extreme&sort=member&order=up&page=0&q=%20%20")
      )
    ).toEqual({})
    expect(listParamsFromSearch(sp("sort=updated&order=desc&page=1"))).toEqual({})
    expect(listParamsFromSearch(sp("page=2.5"))).toEqual({})
  })

  it("caps the search at the API's 64 characters", () => {
    expect(listParamsFromSearch(sp(`q=${"a".repeat(80)}`)).q).toHaveLength(64)
  })
})

describe("isFiltered", () => {
  it("is true for a filter or search, not for sort or page", () => {
    expect(isFiltered({})).toBe(false)
    expect(isFiltered({ sort: "risk", page: 2 })).toBe(false)
    expect(isFiltered({ risk: "high" })).toBe(true)
    expect(isFiltered({ q: "026" })).toBe(true)
  })
})

describe("withParams", () => {
  it("sets and removes keys and returns to page 1 on any change but paging", () => {
    expect(withParams(sp("page=3&risk=low"), { risk: "high" })).toBe("/?risk=high")
    expect(withParams(sp("risk=low"), { risk: null })).toBe("/")
    expect(withParams(sp("risk=low"), { page: 2 })).toBe("/?risk=low&page=2")
  })
})

describe("nextSort and ariaSort", () => {
  it("starts a new column in its natural order and flips the same one", () => {
    expect(nextSort({}, "case")).toEqual({ sort: "case", order: "asc" })
    expect(nextSort({ sort: "case", order: "asc" }, "case")).toEqual({ sort: "case", order: null })
    expect(nextSort({}, "risk")).toEqual({ sort: "risk", order: null })
    expect(nextSort({}, "updated")).toEqual({ sort: null, order: "asc" })
    expect(nextSort({ order: "asc" }, "updated")).toEqual({ sort: null, order: null })
  })

  it("reports the sorted column for assistive tech", () => {
    expect(ariaSort({}, "updated")).toBe("descending")
    expect(ariaSort({}, "case")).toBe("none")
    expect(ariaSort({ sort: "case", order: "asc" }, "case")).toBe("ascending")
  })
})

describe("relativeTime", () => {
  const now = new Date("2026-12-16T12:00:00")
  it("speaks in plain units", () => {
    expect(relativeTime(new Date("2026-12-16T11:59:30"), now)).toBe("just now")
    expect(relativeTime(new Date("2026-12-16T11:58:00"), now)).toBe("2 minutes ago")
    expect(relativeTime(new Date("2026-12-16T09:00:00"), now)).toBe("3 hours ago")
    expect(relativeTime(new Date("2026-12-15T12:00:00"), now)).toBe("yesterday")
  })
})
