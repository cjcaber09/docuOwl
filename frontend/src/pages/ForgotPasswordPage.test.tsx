import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage"
import { renderRoutes } from "@/test/renderRoutes"

const SENT = "If that email has an account, we sent a link. It expires in 30 minutes."

describe("ForgotPasswordPage", () => {
  it("shows the confirmation after sending", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ message: SENT }), { status: 202 })),
    )
    renderRoutes([{ path: "/forgot-password", element: <ForgotPasswordPage /> }], "/forgot-password")

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "reader@example.com" } })
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }))

    expect(await screen.findByText(SENT)).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Send reset link" })).not.toBeInTheDocument()
  })
})
