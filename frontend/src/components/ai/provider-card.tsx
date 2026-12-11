"use client";

import { useState } from "react";
import { ArrowDown, ArrowUp, KeyRound, PlugZap, Trash2 } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import { BILLING_LABELS, STATUS_LABELS, type CheckResult, type Provider } from "@/lib/ai";

const TONES = {
  ok: "bg-emerald-50 text-emerald-700",
  warn: "bg-amber-50 text-amber-800",
  bad: "bg-rose-50 text-rose-700",
  muted: "bg-slate-100 text-slate-500",
};

const BILLING_TONES = {
  subscription: "bg-indigo-50 text-indigo-700",
  api_key: "bg-amber-50 text-amber-800",
  local: "bg-emerald-50 text-emerald-700",
};

type Props = {
  provider: Provider;
  position: number | null; // 1-based position among configured providers
  canMoveUp: boolean;
  canMoveDown: boolean;
  onMove: (direction: -1 | 1) => void;
  onChanged: () => void;
  withReauth: <T>(action: () => Promise<T>) => Promise<T>;
};

const toNumber = (v: string) => (v.trim() === "" ? null : Number(v));

export function ProviderCard({ provider, position, canMoveUp, canMoveDown, onMove, onChanged, withReauth }: Props) {
  const c = provider.config;
  const [enabled, setEnabled] = useState(c?.enabled ?? false);
  const [model, setModel] = useState(c?.model ?? "");
  const [daily, setDaily] = useState(c?.daily_request_limit?.toString() ?? "");
  const [tokens, setTokens] = useState(c?.monthly_token_limit?.toString() ?? "");
  const [apiKey, setApiKey] = useState("");
  const [check, setCheck] = useState<CheckResult | null>(null);
  const [message, setMessage] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const statusKey = check?.status ?? c?.last_status ?? null;
  const status = statusKey ? STATUS_LABELS[statusKey] : null;
  const disabled = !provider.available;

  async function act(action: () => Promise<unknown>, ok: string) {
    setBusy(true);
    setMessage(null);
    try {
      await action();
      setMessage({ tone: "ok", text: ok });
      onChanged();
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  }

  const save = () =>
    act(
      () =>
        api(`/ai/providers/${provider.kind}`, {
          method: "PUT",
          body: JSON.stringify({
            enabled,
            model: model.trim() || null,
            daily_request_limit: toNumber(daily),
            monthly_token_limit: toNumber(tokens),
          }),
        }),
      "Saved.",
    );

  const saveKey = () =>
    act(async () => {
      await withReauth(() =>
        api(`/ai/providers/${provider.kind}/api-key`, { method: "PUT", body: JSON.stringify({ api_key: apiKey }) }),
      );
      setApiKey(""); // never keep the key in the page after saving
    }, "API key saved and encrypted.");

  const removeKey = () => {
    if (!window.confirm(`Remove the ${provider.label} API key? The provider will be turned off.`)) return;
    act(async () => {
      await api(`/ai/providers/${provider.kind}/api-key`, { method: "DELETE" });
      setEnabled(false);
    }, "API key removed.");
  };

  async function runCheck() {
    setBusy(true);
    setMessage(null);
    try {
      const result = await api<CheckResult>(`/ai/providers/${provider.kind}/check`, { method: "POST" });
      setCheck(result);
      if (!model && result.models.length && provider.default_model === null && provider.kind !== "claude_code" && provider.kind !== "codex") {
        setModel(result.models[0]);
      }
      onChanged();
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof ApiError ? e.message : "Check failed." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className={`rounded-xl border bg-white p-4 ${enabled && !disabled ? "border-indigo-200" : "border-slate-200"}`}>
      <header className="flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {position !== null && (
              <span className="flex size-6 items-center justify-center rounded-full bg-slate-800 text-xs font-semibold text-white" title="Order tried">
                {position}
              </span>
            )}
            <h3 className="text-sm font-semibold text-slate-900">{provider.label}</h3>
            <span className={`rounded px-1.5 py-0.5 text-xs font-medium ${BILLING_TONES[provider.billing_mode]}`}>
              {BILLING_LABELS[provider.billing_mode]}
            </span>
            {status && <span className={`rounded px-1.5 py-0.5 text-xs ${TONES[status.tone]}`}>{status.label}</span>}
          </div>
          <p className="mt-1 text-sm text-slate-600">{provider.description}</p>
        </div>
        <div className="flex items-center gap-1">
          {position !== null && (
            <>
              <button type="button" disabled={!canMoveUp} onClick={() => onMove(-1)} aria-label={`Move ${provider.label} up`} className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30">
                <ArrowUp className="size-4" aria-hidden />
              </button>
              <button type="button" disabled={!canMoveDown} onClick={() => onMove(1)} aria-label={`Move ${provider.label} down`} className="rounded p-1 text-slate-500 hover:bg-slate-100 disabled:opacity-30">
                <ArrowDown className="size-4" aria-hidden />
              </button>
            </>
          )}
          <label className="ml-2 inline-flex cursor-pointer items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={enabled}
              disabled={disabled}
              onChange={(e) => setEnabled(e.target.checked)}
              className="size-4 rounded border-slate-300 text-indigo-600"
            />
            Enabled
          </label>
        </div>
      </header>

      {disabled ? (
        <p className="mt-3 text-sm text-slate-500">Only available when the app runs on your own computer.</p>
      ) : (
        <div className="mt-4 space-y-4">
          <p className="text-xs text-slate-500">{provider.setup}</p>

          {provider.needs_api_key && (
            <div>
              <label htmlFor={`${provider.kind}-key`} className="mb-1 block text-sm font-medium text-slate-700">API key</label>
              <div className="flex flex-wrap gap-2">
                <input
                  id={`${provider.kind}-key`}
                  type="password"
                  autoComplete="off"
                  spellCheck={false}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                  placeholder={c?.has_api_key ? `Saved ••••${c.api_key_hint ?? ""} (enter a new key to replace)` : "Paste your key"}
                  className={`${inputClass} max-w-md flex-1 font-mono`}
                />
                <button type="button" onClick={saveKey} disabled={busy || apiKey.trim().length < 10} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50">
                  <KeyRound className="size-4" aria-hidden /> Save key
                </button>
                {c?.has_api_key && (
                  <button type="button" onClick={removeKey} disabled={busy} className="inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-sm text-rose-600 hover:bg-rose-50">
                    <Trash2 className="size-4" aria-hidden /> Remove
                  </button>
                )}
              </div>
              <p className="mt-1 text-xs text-slate-500">Encrypted before it’s stored and never shown again. AI models never see it.</p>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor={`${provider.kind}-model`} className="mb-1 block text-sm font-medium text-slate-700">Model</label>
              <input
                id={`${provider.kind}-model`}
                list={`${provider.kind}-models`}
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder={provider.default_model ?? ""}
                className={inputClass}
              />
              <datalist id={`${provider.kind}-models`}>
                {(check?.models ?? []).map((m) => <option key={m} value={m} />)}
              </datalist>
              <p className="mt-1 text-xs text-slate-500">{provider.model_hint}</p>
            </div>
            <div>
              <label htmlFor={`${provider.kind}-daily`} className="mb-1 block text-sm font-medium text-slate-700">Daily request limit</label>
              <input id={`${provider.kind}-daily`} type="number" min={1} value={daily} onChange={(e) => setDaily(e.target.value)} placeholder="No limit" className={inputClass} />
            </div>
            <div>
              <label htmlFor={`${provider.kind}-tokens`} className="mb-1 block text-sm font-medium text-slate-700">Monthly token limit</label>
              <input id={`${provider.kind}-tokens`} type="number" min={1000} step={1000} value={tokens} onChange={(e) => setTokens(e.target.value)} placeholder="No limit" className={inputClass} />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={save} disabled={busy} className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60">
              Save
            </button>
            <button type="button" onClick={runCheck} disabled={busy} className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60">
              <PlugZap className="size-4" aria-hidden /> Check connection
            </button>
            <span className="text-xs text-slate-400">Checking uses no tokens.</span>
          </div>
          {check?.detail && <p className="text-sm text-slate-600">{check.detail}</p>}
          {message && <p role="status" className={`text-sm ${message.tone === "error" ? "text-rose-600" : "text-emerald-700"}`}>{message.text}</p>}
        </div>
      )}
    </article>
  );
}
