import { describe, expect, it } from "vitest"

import { passwordHints, passwordLength, PASSWORD_MIN_LENGTH } from "./password-rules"

const met = (password: string, username = "cnew", name = "Carla New") =>
  Object.fromEntries(passwordHints(password, username, name).map((h) => [h.id, h.met]))

describe("passwordHints", () => {
  it("needs 15 to 128 characters", () => {
    expect(PASSWORD_MIN_LENGTH).toBe(15)
    expect(met("a".repeat(14)).length).toBe(false)
    expect(met("violet tractor sundial").length).toBe(true)
    expect(met("x".repeat(128)).length).toBe(true)
    expect(met("x".repeat(129)).length).toBe(false)
  })

  it("counts characters as the backend does, not UTF-16 units", () => {
    expect(passwordLength("😀".repeat(15))).toBe(15)
    expect(met("😀".repeat(15)).length).toBe(true)
  })

  it("refuses the username or a name part, ignoring case", () => {
    expect(met("my handle is CNEW forever").personal).toBe(false)
    expect(met("carla likes long walks").personal).toBe(false)
    expect(met("violet tractor sundial").personal).toBe(true)
  })

  it("ignores name parts shorter than three characters", () => {
    expect(met("a wonderful long sentence", "ab", "Al B").personal).toBe(true)
  })

  it("marks nothing as met for an empty password", () => {
    expect(met("")).toEqual({ length: false, personal: false })
  })
})
