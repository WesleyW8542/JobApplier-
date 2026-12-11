"use client";

import { useCallback, useRef, useState, type FormEvent } from "react";
import { ShieldCheck } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";

/**
 * Sensitive actions (saving API keys now, revealing vault passwords later) need a password
 * confirmed within the last few minutes. `withReauth(action)` runs the action, and if the
 * server answers `reauth_required` it asks for the password once and retries.
 */
export function useReauth() {
  const [open, setOpen] = useState(false);
  const resolver = useRef<((ok: boolean) => void) | null>(null);

  const ask = useCallback(
    () =>
      new Promise<boolean>((resolve) => {
        resolver.current = resolve;
        setOpen(true);
      }),
    [],
  );

  const withReauth = useCallback(
    async <T,>(action: () => Promise<T>): Promise<T> => {
      try {
        return await action();
      } catch (e) {
        if (e instanceof ApiError && e.code === "reauth_required" && (await ask())) return action();
        throw e;
      }
    },
    [ask],
  );

  const close = (ok: boolean) => {
    setOpen(false);
    resolver.current?.(ok);
    resolver.current = null;
  };

  const dialog = open ? <ReauthDialog onDone={close} /> : null;
  return { withReauth, dialog };
}

function ReauthDialog({ onDone }: { onDone: (ok: boolean) => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/reauth", { method: "POST", body: JSON.stringify({ password }) });
      onDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn’t confirm your password.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" role="presentation">
      <form
        onSubmit={submit}
        role="dialog"
        aria-modal="true"
        aria-labelledby="reauth-title"
        className="w-full max-w-sm space-y-4 rounded-xl bg-white p-6 shadow-xl"
      >
        <div className="flex items-center gap-2">
          <ShieldCheck className="size-5 text-indigo-600" aria-hidden />
          <h2 id="reauth-title" className="text-base font-semibold text-slate-900">Confirm your password</h2>
        </div>
        <p className="text-sm text-slate-600">This is a sensitive change, so we need to check it’s you.</p>
        <label htmlFor="reauth-password" className="sr-only">Password</label>
        <input
          id="reauth-password"
          type="password"
          autoComplete="current-password"
          autoFocus
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className={inputClass}
        />
        {error && <p className="text-sm text-rose-600">{error}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => onDone(false)} className="rounded-md px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
            Cancel
          </button>
          <button type="submit" disabled={busy} className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60">
            {busy ? "Checking…" : "Confirm"}
          </button>
        </div>
      </form>
    </div>
  );
}
