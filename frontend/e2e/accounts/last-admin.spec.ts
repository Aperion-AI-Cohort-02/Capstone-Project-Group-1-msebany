import { expect, test } from "@playwright/test"

import { authFile, seededAccounts, takeNewAddress } from "./support"

/**
 * Guide ch. 13, last-admin.spec.ts: the only admin cannot demote, disable or delete themselves.
 * The screen offers none of it and says why; the API refuses each one with the reason.
 */

test.use({ storageState: authFile("admin") })

test("the only admin cannot demote, disable or delete themselves", async ({ page }) => {
  const { admin } = seededAccounts()
  await takeNewAddress(page)

  // Only one admin exists in this database: every other account the specs make is not one.
  const list = await page.request.get("/api/admin/users?role=admin&status=active")
  expect(list.status(), await list.text()).toBe(200)
  const admins = ((await list.json()) as { items: { id: string }[] }).items
  expect(admins.map((u) => u.id)).toEqual([admin.id])

  await page.goto(`/admin/users/${admin.id}`)
  await expect(page.getByRole("heading", { level: 1 })).toContainText("(you)")
  await expect(
    page.getByText("Your own role, sign-out, disable and delete are not offered here")
  ).toBeVisible()
  for (const name of ["Disable", "Delete account…", "Sign out everywhere"]) {
    await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0)
  }

  // Asked directly, the API refuses and explains.
  const attempts = [
    { path: "role", data: { role: "reviewer" } },
    { path: "disable", data: undefined },
    { path: "delete", data: { confirm_username: admin.username } },
  ]
  for (const { path, data } of attempts) {
    const res = await page.request.post(`/api/admin/users/${admin.id}/${path}`, { data })
    expect(res.status(), path).toBe(409)
    const { error } = (await res.json()) as { error: { code: string; message: string } }
    expect(error.code).toBe("cannot_change_self")
    expect(error.message).toContain("your own account")
  }

  // Nothing changed.
  const me = await page.request.get(`/api/admin/users/${admin.id}`)
  expect(await me.json()).toMatchObject({ role: "admin", status: "active" })
})
