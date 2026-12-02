import { PrivacyNote } from "@/components/PrivacyNote"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import type { SocialProvider } from "@/lib/socialLogin"

/** "Continue with Google / Facebook". Plain links: the whole round trip happens in the browser and the backend. */
export function SocialLoginButtons({ providers }: { providers: SocialProvider[] }) {
  if (providers.length === 0) return null
  return (
    <div className="grid gap-3">
      {providers.map((provider) => (
        <Button key={provider.id} asChild variant="outline">
          <a href={`/api/auth/${provider.id}/start`}>{provider.label}</a>
        </Button>
      ))}
      <PrivacyNote />
      <div className="flex items-center gap-3 text-xs text-muted-foreground">
        <Separator className="flex-1" />
        or
        <Separator className="flex-1" />
      </div>
    </div>
  )
}
