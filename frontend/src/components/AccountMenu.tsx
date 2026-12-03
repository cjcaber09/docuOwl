import { ChevronsUpDown, LogOut, Moon, Settings, Sun } from "lucide-react"
import { useState } from "react"
import { Link } from "react-router"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { SidebarMenuButton } from "@/components/ui/sidebar"
import { useCurrentUser, useLogout } from "@/hooks/useAuth"
import { useUiStore } from "@/stores/uiStore"

function initial(name: string) {
  return name.trim().charAt(0).toUpperCase() || "?"
}

/** The sidebar footer: who you are, and a menu with Profile & settings, the theme, and Log out. */
export function AccountMenu() {
  const { data: user } = useCurrentUser()
  const logout = useLogout()
  const theme = useUiStore((state) => state.theme)
  const toggleTheme = useUiStore((state) => state.toggleTheme)
  // The dialog lives outside the menu: the menu closes when an item is chosen, which would close the dialog too.
  const [confirmingLogout, setConfirmingLogout] = useState(false)
  const name = user?.displayName || user?.email || ""

  return (
    <>
      {/* modal={false}: a modal menu opening a dialog can leave the page unclickable (a known Radix issue). */}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <SidebarMenuButton size="lg" aria-label={`Account menu, ${name}`}>
            <span
              aria-hidden
              className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-medium text-primary-foreground"
            >
              {initial(name)}
            </span>
            <span className="truncate">{name}</span>
            <ChevronsUpDown className="ml-auto" />
          </SidebarMenuButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="start" className="min-w-56">
          <DropdownMenuItem asChild>
            <Link to="/settings">
              <Settings />
              Profile & settings
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={toggleTheme}>
            {theme === "dark" ? <Sun /> : <Moon />}
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem onSelect={() => setConfirmingLogout(true)}>
            <LogOut />
            Log out
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ConfirmDialog
        open={confirmingLogout}
        onOpenChange={setConfirmingLogout}
        title="Log out?"
        description="You'll need your email and password to log back in. An answer that's still being written will be lost."
        confirmLabel="Log out"
        onConfirm={() => logout.mutate()}
      />
    </>
  )
}
