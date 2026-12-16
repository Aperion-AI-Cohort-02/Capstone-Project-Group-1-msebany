import "@testing-library/jest-dom/vitest"

import { cleanup } from "@testing-library/react"
import { afterEach, vi } from "vitest"

// "server-only" throws outside a React Server Component bundle; unit tests import server
// modules (the DEMO_USERS parser) directly.
vi.mock("server-only", () => ({}))

// jsdom has no matchMedia (used by next-themes and the sidebar's breakpoint hooks).
// Default: a 1280 px desktop that prefers light mode.
if (!window.matchMedia) {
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
if (!("ResizeObserver" in window)) {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  Object.defineProperty(window, "ResizeObserver", { writable: true, value: ResizeObserverStub })
}

afterEach(() => {
  cleanup()
  document.documentElement.className = ""
  window.localStorage.clear()
})
