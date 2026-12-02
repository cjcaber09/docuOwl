import type { AppConfig } from "@/lib/apiTypes"

export type SocialProvider = { id: "google" | "facebook"; label: string }

const PROVIDERS: SocialProvider[] = [
  { id: "google", label: "Continue with Google" },
  { id: "facebook", label: "Continue with Facebook" },
]

/** The providers the backend has switched on (none until the config has loaded). */
export function enabledProviders(config: AppConfig | undefined): SocialProvider[] {
  if (!config) return []
  return PROVIDERS.filter((provider) => (provider.id === "google" ? config.googleEnabled : config.facebookEnabled))
}

const GENERIC = "Couldn't log in with Google or Facebook right now. Please try again."

// The codes the backend puts in /login?error=… after a Google or Facebook login.
const MESSAGES: Record<string, string> = {
  cancelled: "Login was cancelled.",
  expired: "That login link expired. Please try again.",
  use_password:
    "An account with this email already exists. Log in the way you did before, with your password or Google.",
  no_email: "Facebook didn't share your email address, so Owl can't create an account.",
  failed: GENERIC,
}

export function socialLoginError(code: string | null): string | undefined {
  if (!code) return undefined
  return MESSAGES[code] ?? GENERIC
}
