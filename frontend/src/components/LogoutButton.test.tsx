import { fireEvent, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { LogoutButton } from "@/components/LogoutButton"
import { SidebarProvider } from "@/components/ui/sidebar"
import { renderRoutes } from "@/test/renderRoutes"

function openLogoutQuestion() {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })))
  // The sidebar checks the screen size; the test browser has no matchMedia, so give it a desktop-sized answer.
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  renderRoutes(
    [
      {
        path: "/chat",
        element: (
          <SidebarProvider>
            <LogoutButton email="reader@example.com" />
          </SidebarProvider>
        ),
      },
      { path: "/login", element: <p>Login page</p> },
    ],
    "/chat",
  )
  fireEvent.click(screen.getByRole("button", { name: "Log out (reader@example.com)" }))
}

describe("LogoutButton", () => {
  it("stays logged in when the user cancels", async () => {
    openLogoutQuestion()

    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }))

    expect(fetch).not.toHaveBeenCalled()
    expect(screen.queryByText("Login page")).not.toBeInTheDocument()
  })

  it("logs out after the user confirms", async () => {
    openLogoutQuestion()

    fireEvent.click(await screen.findByRole("button", { name: "Log out" }))

    expect(await screen.findByText("Login page")).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith("/api/auth/logout", expect.objectContaining({ method: "POST" }))
  })
})
