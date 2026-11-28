import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router"
import { toast } from "sonner"
import { ApiError, apiFetch } from "@/lib/api"
import type { User } from "@/lib/apiTypes"
import { CURRENT_USER_KEY } from "@/lib/queryClient"
import type { ForgotPasswordValues, LoginValues, SignupValues } from "@/lib/validation"
import { useAnswerStore } from "@/stores/answerStore"

/** The logged-in user, or null when nobody is logged in. */
export function useCurrentUser() {
  return useQuery({
    queryKey: CURRENT_USER_KEY,
    queryFn: async () => {
      try {
        return await apiFetch<User>("/auth/me")
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: Infinity,
  })
}

/** After login or sign-up: remember who is logged in, then open the chat. */
function useEnterApp() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return (user: User) => {
    queryClient.setQueryData(CURRENT_USER_KEY, user)
    navigate("/chat", { replace: true })
  }
}

export function useLogin() {
  const enterApp = useEnterApp()
  return useMutation({
    mutationFn: (values: LoginValues) => apiFetch<User>("/auth/login", { method: "POST", body: values }),
    onSuccess: enterApp,
  })
}

export function useSignup() {
  const enterApp = useEnterApp()
  return useMutation({
    mutationFn: ({ email, password }: SignupValues) =>
      apiFetch<User>("/auth/signup", { method: "POST", body: { email, password } }),
    onSuccess: enterApp,
  })
}

/** Forgets every piece of the user's data so the next person on this browser sees none of it, then shows login. */
function useLeaveApp() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  return () => {
    queryClient.clear()
    useAnswerStore.getState().clear()
    queryClient.setQueryData(CURRENT_USER_KEY, null)
    navigate("/login", { replace: true })
  }
}

export function useLogout() {
  const leaveApp = useLeaveApp()
  return useMutation({
    mutationFn: () => apiFetch<null>("/auth/logout", { method: "POST" }),
    onSettled: leaveApp,
  })
}

export function useForgotPassword() {
  return useMutation({
    mutationFn: (values: ForgotPasswordValues) =>
      apiFetch<{ message: string }>("/auth/forgot-password", { method: "POST", body: values }),
  })
}

export function useResetPassword() {
  const leaveApp = useLeaveApp()
  return useMutation({
    mutationFn: (values: { token: string; password: string }) =>
      apiFetch<null>("/auth/reset-password", { method: "POST", body: values }),
    // The reset logged this account out everywhere, including any session in this browser.
    onSuccess: () => {
      leaveApp()
      toast.success("Password changed. Please log in.")
    },
  })
}
