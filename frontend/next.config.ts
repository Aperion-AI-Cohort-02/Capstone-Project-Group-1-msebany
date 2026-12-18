import type { NextConfig } from "next"

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  async headers() {
    // The emailed links' tokens never leave the browser in a Referer header (guide ch. 6, 7);
    // /forgot-password too, as it is where the reset journey starts.
    return ["/invite", "/forgot-password", "/reset-password"].map((source) => ({
      source,
      headers: [{ key: "Referrer-Policy", value: "no-referrer" }],
    }))
  },
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
}

export default nextConfig
