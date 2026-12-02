import { screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { LoginPage } from "@/pages/LoginPage"
import { renderRoutes } from "@/test/renderRoutes"

function renderLogin(path: string, config: { googleEnabled: boolean; facebookEnabled: boolean }) {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(JSON.stringify({ storageEnabled: false, emailEnabled: false, ...config }), { status: 200 }),
    ),
  )
  renderRoutes([{ path: "/login", element: <LoginPage /> }], path)
}

describe("LoginPage", () => {
  it("shows only the providers that are on", async () => {
    renderLogin("/login", { googleEnabled: true, facebookEnabled: false })

    const google = await screen.findByRole("link", { name: "Continue with Google" })
    expect(google).toHaveAttribute("href", "/api/auth/google/start")
    expect(screen.queryByRole("link", { name: "Continue with Facebook" })).not.toBeInTheDocument()
  })

  it("explains a provider login that needs the password", async () => {
    renderLogin("/login?error=use_password", { googleEnabled: true, facebookEnabled: true })

    expect(
      await screen.findByText(
        "An account with this email already exists. Log in the way you did before, with your password or Google.",
      ),
    ).toBeInTheDocument()
  })

  it("shows a general message for an unknown error code", async () => {
    renderLogin("/login?error=something-new", { googleEnabled: true, facebookEnabled: true })

    expect(
      await screen.findByText("Couldn't log in with Google or Facebook right now. Please try again."),
    ).toBeInTheDocument()
  })
})
