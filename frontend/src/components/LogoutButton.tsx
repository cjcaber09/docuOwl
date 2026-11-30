import { LogOut } from "lucide-react"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { SidebarMenuButton } from "@/components/ui/sidebar"
import { useLogout } from "@/hooks/useAuth"

/** The sidebar's Log out button. It asks first, because it sits where it's easy to click by accident. */
export function LogoutButton({ email }: { email: string | undefined }) {
  const logout = useLogout()
  return (
    <ConfirmDialog
      trigger={
        <SidebarMenuButton disabled={logout.isPending}>
          <LogOut />
          <span className="truncate">Log out ({email})</span>
        </SidebarMenuButton>
      }
      title="Log out?"
      description="You'll need your email and password to log back in. An answer that's still being written will be lost."
      confirmLabel="Log out"
      onConfirm={() => logout.mutate()}
    />
  )
}
