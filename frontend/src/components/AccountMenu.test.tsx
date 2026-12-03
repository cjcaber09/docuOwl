import { fireEvent, screen, waitFor, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { AccountMenu } from "@/components/AccountMenu"
import { SidebarProvider } from "@/components/ui/sidebar"
import { renderRoutes } from "@/test/renderRoutes"

const USER = {
  id: "u1",
  email: "reader@example.com",
  displayName: "Ada",
  hasPassword: true,
  canSetPassword: false,
  providers: [],
  createdAt: "2026-11-19T00:00:00Z",
}

function renderMenu() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) =>
      url.endsWith("/auth/me") ? new Response(JSON.stringify(USER)) : new Response(null, { status: 204 }),
    ),
  )
  // The test browser lacks this, and the menu needs it to position itself.
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  )
  renderRoutes(
    [
      {
        path: "/chat",
        element: (
          <SidebarProvider>
            <AccountMenu />
          </SidebarProvider>
        ),
      },
      { path: "/login", element: <p>Login page</p> },
    ],
    "/chat",
  )
}

async function chooseLogOut() {
  // Radix menus open on pointer or keyboard, not a plain click event.
  fireEvent.keyDown(await screen.findByRole("button", { name: /Account menu/ }), { key: "Enter" })
  fireEvent.click(await screen.findByRole("menuitem", { name: "Log out" }))
}

describe("AccountMenu", () => {
  it("shows the display name and its initial", async () => {
    renderMenu()

    const button = await screen.findByRole("button", { name: /Account menu/ })
    expect(await within(button).findByText("Ada")).toBeInTheDocument()
    expect(within(button).getByText("A")).toBeInTheDocument() // the round initial, separate from the name
  })

  it("asks before logging out, and Cancel keeps you logged in", async () => {
    renderMenu()
    await chooseLogOut()

    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }))

    expect(vi.mocked(fetch).mock.calls.some(([url]) => String(url).endsWith("/auth/logout"))).toBe(false)
    // The page must be clickable again once the dialog has closed (a frozen page stays "none" and fails).
    await waitFor(() => expect(document.body.style.pointerEvents).not.toBe("none"))
  })

  it("logs out after the user confirms", async () => {
    renderMenu()
    await chooseLogOut()

    fireEvent.click(await screen.findByRole("button", { name: "Log out" }))

    expect(await screen.findByText("Login page")).toBeInTheDocument()
  })
})
