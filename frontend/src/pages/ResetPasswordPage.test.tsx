import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ResetPasswordPage } from "@/pages/ResetPasswordPage"
import { renderRoutes } from "@/test/renderRoutes"

function renderWithToken() {
  renderRoutes(
    [
      { path: "/reset-password", element: <ResetPasswordPage /> },
      { path: "/login", element: <p>Login page</p> },
    ],
    "/reset-password?token=abc",
  )
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "a brand new password" } })
  fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "a brand new password" } })
  fireEvent.click(screen.getByRole("button", { name: "Save new password" }))
}

describe("ResetPasswordPage", () => {
  it("sends the token and goes to the login page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(null, { status: 204 })),
    )

    renderWithToken()

    expect(await screen.findByText("Login page")).toBeInTheDocument()
    const [, init] = vi.mocked(fetch).mock.calls[0]
    expect(JSON.parse(String(init?.body))).toEqual({ token: "abc", password: "a brand new password" })
  })

  it("explains an invalid or expired link", async () => {
    const detail = "This reset link is invalid or has expired."
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail }), { status: 400 })),
    )

    renderWithToken()

    expect(await screen.findByText(detail)).toBeInTheDocument()
  })
})
