import { describe, expect, it } from "vitest"

import { loginSchema } from "@/lib/auth/login-schema"

// Moved from demo-users.test.ts when the demo sign-in was removed (ACC-17).
describe("loginSchema", () => {
  it("asks for both fields in plain words", () => {
    const result = loginSchema.safeParse({ username: " ", password: "" })
    expect(result.success).toBe(false)
    const messages = result.error?.issues.map((issue) => issue.message)
    expect(messages).toEqual(["Enter your username.", "Enter your password."])
  })
})
