import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, useMemo, type ReactNode } from "react";
import { api, ApiError, setUnauthorizedHandler } from "@/services/api";
import type { User } from "@/types/api";

interface Auth {
  user: User | null;
  loading: boolean;
  error: Error | null;
  setUser: (user: User) => void;
  login: (email: string, password: string) => Promise<User>;
  register: (email: string, password: string, displayName: string) => Promise<User>;
  logout: () => Promise<void>;
  continueAsGuest: () => Promise<User>;
}

const AuthContext = createContext<Auth | null>(null);
const ME = ["me"];

export function AuthProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const me = useQuery({
    queryKey: ME,
    queryFn: async () => {
      try {
        return await api.get<User>("/auth/me");
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });

  const value = useMemo<Auth>(() => {
    const clearPersonalData = () =>
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    const signedIn = (user: User) => {
      clearPersonalData(); // never show one account's cached data to another
      client.setQueryData(ME, user);
      return user;
    };
    return {
      user: me.data ?? null,
      loading: me.isPending,
      error: me.error,
      setUser: (user) => client.setQueryData(ME, user),
      login: async (email, password) =>
        signedIn(await api.post<User>("/auth/login", { email, password })),
      register: async (email, password, display_name) =>
        signedIn(await api.post<User>("/auth/register", { email, password, display_name })),
      continueAsGuest: async () => signedIn(await api.post<User>("/auth/guest")),
      logout: async () => {
        await api.post("/auth/logout");
        client.setQueryData(ME, null);
        clearPersonalData();
      },
    };
  }, [client, me.data, me.isPending, me.error]);

  useEffect(() => {
    // An expired session anywhere returns the app to the sign-in screen.
    setUnauthorizedHandler(() => client.setQueryData(ME, null));
    return () => setUnauthorizedHandler(null);
  }, [client]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): Auth {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
