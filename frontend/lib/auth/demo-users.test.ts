import bcrypt from "bcryptjs"
import { describe, expect, it } from "vitest"

import { parseDemoUsers, verifyDemoUser } from "@/lib/auth/demo-users"
import { loginSchema } from "@/lib/auth/login-schema"

// Low cost keeps the tests fast; production hashes use cost 12.
const HASH_A = bcrypt.hashSync("correct horse", 4)
const HASH_B = bcrypt.hashSync("battery staple", 4)
const RAW = `reviewer1:${HASH_A}, reviewer2:${HASH_B}`

describe("parseDemoUsers", () => {
  it("reads user:hash pairs separated by commas", () => {
    const users = parseDemoUsers(RAW)
    expect([...users.keys()]).toEqual(["reviewer1", "reviewer2"])
    expect(users.get("reviewer1")).toBe(HASH_A)
  })

  it("returns no users for an empty or missing value", () => {
    expect(parseDemoUsers(undefined).size).toBe(0)
    expect(parseDemoUsers("").size).toBe(0)
  })

  it("skips entries that are not a username and a bcrypt hash", () => {
    const users = parseDemoUsers(
      `plain:password123,:${HASH_A},no-colon,bad name:${HASH_A},reviewer1:${HASH_A}`
    )
    expect([...users.keys()]).toEqual(["reviewer1"])
  })
})

describe("verifyDemoUser", () => {
  it("returns the user for the right password", async () => {
    await expect(verifyDemoUser("reviewer2", "battery staple", RAW)).resolves.toEqual({
      id: "reviewer2",
      name: "reviewer2",
    })
  })

  it("rejects a wrong password, an unknown user and an empty DEMO_USERS", async () => {
    await expect(verifyDemoUser("reviewer1", "battery staple", RAW)).resolves.toBeNull()
    await expect(verifyDemoUser("nobody", "correct horse", RAW)).resolves.toBeNull()
    await expect(verifyDemoUser("reviewer1", "correct horse", "")).resolves.toBeNull()
  })
})

describe("loginSchema", () => {
  it("asks for both fields in plain words", () => {
    const result = loginSchema.safeParse({ username: " ", password: "" })
    expect(result.success).toBe(false)
    const messages = result.error?.issues.map((issue) => issue.message)
    expect(messages).toEqual(["Enter your username.", "Enter your password."])
  })
})
