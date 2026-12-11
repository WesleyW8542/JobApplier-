"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { inputClass } from "@/components/form";
import { api } from "@/lib/api";

/** Permanently deletes the account: needs the password and the account email typed again. */
export function DeleteAccount() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function remove(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api("/auth/me", { method: "DELETE", body: JSON.stringify({ password, confirm_email: email }) });
      router.replace("/login");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t delete the account.");
      setBusy(false);
    }
  }

  return (
    <section className="mt-10 space-y-3 rounded-xl border border-rose-200 bg-white p-5">
      <h2 className="font-semibold text-rose-800">Delete account</h2>
      <p className="text-sm text-slate-700">
        Removes your profile, documents, knowledge base, saved logins, mailbox connections, applications and reports
        from this app. Mail in your mailbox and anything already sent to a portal aren’t affected. This can’t be undone.
      </p>
      {!open ? (
        <button type="button" onClick={() => setOpen(true)}
          className="rounded-lg border border-rose-300 px-3 py-1.5 text-sm font-medium text-rose-700 hover:bg-rose-50">
          Delete my account…
        </button>
      ) : (
        <form onSubmit={remove} className="max-w-sm space-y-3">
          <label className="block text-sm font-medium text-slate-700">
            Account email
            <input type="email" required autoComplete="off" className={`${inputClass} mt-1`} value={email}
              onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            Password
            <input type="password" required autoComplete="current-password" className={`${inputClass} mt-1`}
              value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={busy}
              className="rounded-lg bg-rose-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-rose-700 disabled:opacity-50">
              {busy ? "Deleting…" : "Permanently delete"}
            </button>
            <button type="button" onClick={() => setOpen(false)} className="rounded-lg px-3 py-1.5 text-sm text-slate-700">
              Cancel
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
