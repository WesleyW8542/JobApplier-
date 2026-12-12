"use client";

import { useEffect, useState } from "react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";

const states: Record<string, string> = {
  not_started: "No practice session yet.",
  authorization_required: "This portal needs an account. Allow synthetic registration to continue.",
  signed_in: "Practice portal signed in. The browser session was saved.",
  reused: "Existing practice browser session reused.",
  expired: "The saved session expired. Run the practice portal to sign in again.",
  manual_account: "A usable practice login is unavailable. Review the account status in your vault.",
  captcha: "Paused for a CAPTCHA prompt.",
  mfa: "Paused for a multi-factor authentication prompt.",
  rate_limited: "The practice portal requested a pause. Try again later.",
  awaiting_verification: "Waiting for a unique, valid practice verification message.",
  needs_attention: "The practice portal rejected the login. Review the saved account before retrying.",
  browser_failed: "The browser run could not finish. Check that Playwright Chromium is installed.",
};

type Practice = { status: string; account_id: string | null; expires_at: string | null };

export function PracticePortalPanel({ onUpdate }: { onUpdate: () => Promise<void> }) {
  const { withReauth, dialog } = useReauth();
  const [practice, setPractice] = useState<Practice | null>(null);
  const [allowRegistration, setAllowRegistration] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [live, setLive] = useState<boolean | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api<{ employer_submission: boolean }>("/automation/status", { signal: controller.signal })
      .then((status) => setLive(status.employer_submission))
      .catch(() => setLive(false));
    api<Practice>("/portal/practice", { signal: controller.signal }).then(setPractice).catch((err) => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, []);

  async function run() {
    setBusy(true);
    setError("");
    try {
      const result = await withReauth(() => api<Practice>("/portal/practice", {
        method: "POST",
        body: JSON.stringify({ authorize_registration: allowRegistration }),
      }));
      setAllowRegistration(false);
      setPractice(result);
      await onUpdate();
    } catch (err) {
      setError(err instanceof Error ? err.message : "The practice run could not finish.");
    } finally {
      setBusy(false);
    }
  }

  // The practice portal only exists for testing; hide it once real employer forms are on.
  if (live !== false) return null;

  return (
    <section aria-labelledby="practice-portal-title" className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
      <div>
        <h2 id="practice-portal-title" className="font-semibold text-slate-900">Practice portal</h2>
        <p className="text-sm text-slate-600">Try registration, email verification, and sign-in on a synthetic portal with a mock mailbox.</p>
      </div>
      {practice && (
        <p role="status" className="text-sm text-slate-800">
          {states[practice.status] ?? "The practice portal paused."}
        </p>
      )}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" checked={allowRegistration} disabled={busy} onChange={(e) => setAllowRegistration(e.target.checked)} />
        Allow creating a synthetic account for this run
      </label>
      <button type="button" disabled={busy} onClick={run} className="rounded-md border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50">
        {busy ? "Running practice portal…" : "Run practice portal"}
      </button>
      {dialog}
    </section>
  );
}
