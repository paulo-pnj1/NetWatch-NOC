"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler } from "./api";
import type { User } from "./types";

type Auth = { user: User; logout: () => Promise<void>; isAdmin: boolean };
const AuthContext = createContext<Auth | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    setUnauthorizedHandler(() => router.replace("/login"));
    api<User>("/auth/me").then(setUser).catch(() => router.replace("/login"));
    return () => setUnauthorizedHandler(null);
  }, [router]);

  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }, [router]);

  if (!user) return <div className="p-8 text-sm text-slate-500">Loading…</div>;
  return (
    <AuthContext.Provider value={{ user, logout, isAdmin: user.role === "administrator" }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): Auth {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth outside AuthProvider");
  return value;
}
