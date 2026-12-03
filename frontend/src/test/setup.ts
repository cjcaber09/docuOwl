import "@testing-library/jest-dom/vitest"
import { cleanup } from "@testing-library/react"
import { afterEach, vi } from "vitest"

// The test browser has no matchMedia, and the theme store asks for it as soon as it's imported.
window.matchMedia ??= () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) as never

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
