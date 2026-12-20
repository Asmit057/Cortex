import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/core/api/client";

export interface Session {
  authenticated: boolean;
  password_required: boolean;
}

export const sessionKey = ["session"] as const;

type SessionResponse = { data: Session };

export const AuthAPI = {
  getSession: async () =>
    (await apiClient.get<never, SessionResponse>("/auth/session")).data,
  login: async (password: string) =>
    (await apiClient.post<never, SessionResponse>("/auth/login", { password }))
      .data,
  logout: async () =>
    (await apiClient.post<never, SessionResponse>("/auth/logout")).data,
};

export function useSession() {
  return useQuery({
    queryKey: sessionKey,
    queryFn: AuthAPI.getSession,
    staleTime: Infinity,
  });
}
