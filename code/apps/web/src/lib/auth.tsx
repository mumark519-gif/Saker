import React, { createContext, useContext, useEffect, useState } from "react";
import { api, setCsrf, type User } from "./api";
import { sharedSignIn, signOutEverywhereUrl } from "./sharedSignIn";

type AuthState = {
  user: User | null;
  loading: boolean;
  refresh: () => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = async () => {
    try {
      const me = await api.me();
      setUser(me);
      try {
        const csrf = await api.csrf();
        setCsrf(csrf.csrf_token);
      } catch {
        /* ignore */
      }
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void refresh();
  }, []);

  const logout = async () => {
    try {
      await api.logout();
    } catch {
      /* already signed out here */
    } finally {
      setUser(null);
    }
    // One sign-in, one sign-out: also sign out of Saker Work.
    if (sharedSignIn) window.location.assign(signOutEverywhereUrl());
  };

  return <AuthContext.Provider value={{ user, loading, refresh, logout }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("AuthProvider missing");
  return ctx;
}

/** The signed-in person, or null when there's no AuthProvider (marketing pages rendered on their own, tests). */
export function useOptionalUser() {
  return useContext(AuthContext)?.user ?? null;
}
