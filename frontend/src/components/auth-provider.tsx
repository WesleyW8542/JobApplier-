"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, ApiError, type Me } from "@/lib/api";

type AuthState = { user: Me; logout: () => Promise<void> };

const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}

/**
 * Confirms the session with the backend before rendering private pages.
 * proxy.ts only checks that a cookie exists; this is the real check.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Me>("/auth/me")
      .then((me) => !cancelled && setUser(me))
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          router.replace(`/login?next=${encodeURIComponent(pathname)}`);
        } else {
          setError(err instanceof Error ? err.message : "Something went wrong.");
        }
      });
    return () => {
      cancelled = true;
    };
    // Only on first mount: the session doesn't change between client navigations.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const logout = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }, [router]);

  if (error) {
    return (
      <div className="flex h-full items-center justify-center p-6">
        <p className="rounded-md bg-rose-50 px-4 py-3 text-sm text-rose-700">{error}</p>
      </div>
    );
  }
  if (!user) {
    return (
      <div className="flex h-full items-center justify-center" aria-live="polite">
        <p className="text-sm text-slate-500">Loading…</p>
      </div>
    );
  }
  return <AuthContext.Provider value={{ user, logout }}>{children}</AuthContext.Provider>;
}
