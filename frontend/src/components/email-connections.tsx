"use client";

import { Mail } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";

const NAMES = { gmail: "Gmail", outlook: "Outlook" };
const OUTCOMES: Record<string, string> = {
  connected: "Mailbox connected.",
  cancelled: "Email consent was cancelled.",
  invalid_state: "The connection request expired. Start again from this page.",
  connection_failed: "The provider could not connect. Check its OAuth settings and try again.",
  different_mailbox: "Disconnect the existing mailbox before connecting a different one.",
};

type Provider = keyof typeof NAMES;
type ProviderState = {
  provider: Provider;
  configured: boolean;
  connection: { mailbox: string; status: "connected" | "reconnect" } | null;
};

const control = "rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50 disabled:opacity-50";

export function EmailConnections() {
  const { withReauth, dialog } = useReauth();
  const outcome = useSearchParams().get("connection");
  const [providers, setProviders] = useState<ProviderState[] | null>(null);
  const [busy, setBusy] = useState<Provider | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<ProviderState[]>("/email", { signal: controller.signal }).then(setProviders).catch((err) => {
      if (!controller.signal.aborted) setError(err.message);
    });
    return () => controller.abort();
  }, []);

  async function act(provider: Provider, action: "connect" | "check" | "disconnect") {
    if (action === "disconnect" && !window.confirm(`Disconnect ${NAMES[provider]} from JobApplier?`)) return;
    setBusy(provider);
    setError("");
    setNotice("");
    try {
      if (action === "connect") {
        const result = await withReauth(() => api<{ authorization_url: string }>(`/email/${provider}/start`, { method: "POST" }));
        window.location.assign(result.authorization_url);
        return;
      }
      if (action === "disconnect") {
        const result = await withReauth(() => api<{ revoked: boolean }>(`/email/${provider}`, { method: "DELETE" }));
        setNotice(result.revoked ? "The provider grant was revoked and the mailbox was disconnected." :
          "Mailbox disconnected. To remove its consent grant, open your provider’s account permissions.");
      } else {
        const result = await api<{ status: string }>(`/email/${provider}/check`, { method: "POST" });
        setNotice(result.status === "connected" ? "Connection verified." : "Provider consent expired.");
      }
      setProviders(await api<ProviderState[]>("/email"));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Email connection could not be updated.");
    } finally {
      setBusy(null);
    }
  }

  const visibleProviders = providers?.filter(
    ({ provider, connection }) => provider === "gmail" || connection !== null,
  );

  return (
    <div className="space-y-4">
      {(notice || (outcome && Object.hasOwn(OUTCOMES, outcome))) && (
        <p role="status" className="rounded-md bg-slate-100 p-3 text-sm text-slate-800">{notice || (outcome && OUTCOMES[outcome])}</p>
      )}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      {!providers && !error && <p role="status">Loading email connections…</p>}
      <div className="grid gap-4 md:grid-cols-2">
        {visibleProviders?.map(({ provider, configured, connection }) => (
          <section key={provider} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center gap-2">
              <Mail size={18} className="text-indigo-700" aria-hidden />
              <h2 className="font-semibold text-slate-900">{NAMES[provider]}</h2>
            </div>
            {connection ? (
              <div className="space-y-1 text-sm">
                <p className="break-all font-medium">{connection.mailbox}</p>
                <p className="text-slate-600">{connection.status === "connected" ? "Connected" : provider === "gmail" ? "Reconnect required" : "Connection expired"}</p>
              </div>
            ) : (
              <p className="text-sm text-slate-600">{configured ? "No mailbox connected." : "Set the OAuth client ID and secret in the server environment to connect."}</p>
            )}
            <div className="flex flex-wrap gap-2">
              {provider === "gmail" && (
                <button type="button" className={control} disabled={busy !== null || !configured} onClick={() => act(provider, "connect")}>
                  {connection ? "Reconnect" : "Connect"} Gmail
                </button>
              )}
              {connection && (
                <>
                  <button type="button" className={control} disabled={busy !== null || !configured} onClick={() => act(provider, "check")}>
                    Check connection
                  </button>
                  <button type="button" className={control} disabled={busy !== null} onClick={() => act(provider, "disconnect")}>
                    Disconnect
                  </button>
                </>
              )}
            </div>
          </section>
        ))}
      </div>
      {dialog}
    </div>
  );
}
