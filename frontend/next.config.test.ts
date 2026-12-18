import { describe, expect, it } from "vitest"

import nextConfig from "./next.config"

// Guide ch. 14 checklist (ACC-16): the pages that carry a token in the URL fragment are sent
// with Referrer-Policy: no-referrer, so no Referer header can leak where the link came from.
describe("next.config headers", () => {
  it.each(["/invite", "/forgot-password", "/reset-password"])(
    "sends Referrer-Policy: no-referrer on %s",
    async (page) => {
      const rules = (await nextConfig.headers?.()) ?? []
      const rule = rules.find((r) => r.source === page)
      expect(rule?.headers).toContainEqual({ key: "Referrer-Policy", value: "no-referrer" })
    }
  )
})
