"use client";

import { LogOut } from "lucide-react";
import { useAuth } from "@/components/auth-provider";

export function UserMenu() {
  const { user, logout } = useAuth();
  return (
    <div className="flex items-center gap-2 border-l border-slate-200 pl-3">
      <span className="flex size-8 items-center justify-center rounded-full bg-indigo-100 text-xs font-semibold uppercase text-indigo-700" aria-hidden>
        {user.email[0]}
      </span>
      <span className="hidden max-w-48 truncate text-sm text-slate-600 sm:block">{user.email}</span>
      <button
        type="button"
        onClick={logout}
        className="inline-flex items-center gap-1.5 rounded-md px-2 py-1.5 text-sm text-slate-500 hover:bg-slate-50 hover:text-slate-900"
      >
        <LogOut className="size-4" aria-hidden />
        <span className="sr-only sm:not-sr-only">Sign out</span>
      </button>
    </div>
  );
}
