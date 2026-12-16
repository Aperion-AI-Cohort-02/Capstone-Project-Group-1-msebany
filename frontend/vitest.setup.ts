import "@testing-library/jest-dom/vitest"

import { cleanup } from "@testing-library/react"
import { afterEach, vi } from "vitest"

// "server-only" throws outside a React Server Component bundle; unit tests import server
// modules (the DEMO_USERS parser) directly.
vi.mock("server-only", () => ({}))

// Route-handler tests run in the node environment (no window): the browser stubs below and the
// DOM cleanup apply to jsdom tests only.
const isBrowser = typeof window !== "undefined"

// jsdom has no matchMedia (used by next-themes and the sidebar's breakpoint hooks).
// Default: a 1280 px desktop that prefers light mode.
if (isBrowser && !window.matchMedia) {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string): MediaQueryList => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  })
}

// jsdom has no ResizeObserver; Radix popovers and tooltips measure with it.
if (isBrowser && !("ResizeObserver" in window)) {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  Object.defineProperty(window, "ResizeObserver", { writable: true, value: ResizeObserverStub })
}

afterEach(() => {
  if (!isBrowser) return
  cleanup()
  document.documentElement.className = ""
  window.localStorage.clear()
})
