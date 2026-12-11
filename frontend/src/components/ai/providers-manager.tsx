"use client";

import { useCallback, useEffect, useState } from "react";
import { ArrowRightLeft, FlaskConical } from "lucide-react";
import { ProviderCard } from "@/components/ai/provider-card";
import { useReauth } from "@/components/reauth-dialog";
import { api, ApiError } from "@/lib/api";
import { OUTCOME_LABELS, type AISettings, type Attempt, type Provider, type TestRun, type Usage } from "@/lib/ai";

export function ProvidersManager() {
  const [providers, setProviders] = useState<Provider[] | null>(null);
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { withReauth, dialog } = useReauth();

  const refresh = useCallback(async () => {
    try {
      const [p, s, u] = await Promise.all([
        api<Provider[]>("/ai/providers"),
        api<AISettings>("/ai/settings"),
        api<Usage>("/ai/usage"),
      ]);
      setProviders(p);
      setSettings(s);
      setUsage(u);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t load AI providers.");
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    refresh();
  }, [refresh]);

  const configured = (providers ?? []).filter((p) => p.config);
  const unconfigured = (providers ?? []).filter((p) => !p.config);

  async function move(kind: string, direction: -1 | 1) {
    const order = configured.map((p) => p.kind);
    const i = order.indexOf(kind as Provider["kind"]);
    const j = i + direction;
    if (j < 0 || j >= order.length) return;
    [order[i], order[j]] = [order[j], order[i]];
    await api("/ai/providers-order", { method: "PUT", body: JSON.stringify({ order }) });
    refresh();
  }

  async function saveSettings(next: AISettings) {
    // Only the fallback switches: the usage slider is saved by the panel above.
    const body = { allow_fallback: next.allow_fallback, allow_paid_fallback: next.allow_paid_fallback };
    setSettings(await api<AISettings>("/ai/settings", { method: "PUT", body: JSON.stringify(body) }));
  }

  if (error) return <p className="text-sm text-rose-600">{error}</p>;
  if (!providers || !settings) return <p className="text-sm text-slate-500">Loading…</p>;

  const card = (p: Provider, index: number | null) => (
    <ProviderCard
      key={`${p.kind}-${p.config?.priority ?? "new"}-${p.config?.has_api_key}`}
      provider={p}
      position={index === null ? null : index + 1}
      canMoveUp={index !== null && index > 0}
      canMoveDown={index !== null && index < configured.length - 1}
      onMove={(d) => move(p.kind, d)}
      onChanged={refresh}
      withReauth={withReauth}
    />
  );

  return (
    <div className="space-y-8">
      {dialog}

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-slate-800">Your providers</h2>
        <p className="text-sm text-slate-600">
          Tried in this order. Prefer the plans you already pay for (Claude Code, Codex) or a free local model; API
          keys are billed per use.
        </p>
        {configured.length === 0 && (
          <p className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
            None set up yet. Pick one below, then check the connection.
          </p>
        )}
        {configured.map((p, i) => card(p, i))}
      </section>

      <FallbackSettings settings={settings} onChange={saveSettings} />

      <TestRunPanel onDone={refresh} />

      {unconfigured.length > 0 && (
        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-slate-800">Add a provider</h2>
          {unconfigured.map((p) => card(p, null))}
        </section>
      )}

      {usage && <UsagePanel usage={usage} providers={providers} />}
    </div>
  );
}

function FallbackSettings({ settings, onChange }: { settings: AISettings; onChange: (s: AISettings) => void }) {
  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
        <ArrowRightLeft className="size-4" aria-hidden /> When a provider can’t answer
      </h2>
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          checked={settings.allow_fallback}
          onChange={(e) => onChange({ ...settings, allow_fallback: e.target.checked, allow_paid_fallback: e.target.checked && settings.allow_paid_fallback })}
          className="mt-0.5 size-4 rounded border-slate-300 text-indigo-600"
        />
        <span>
          <span className="font-medium text-slate-800">Try the next provider in my list</span>
          <span className="block text-slate-500">
            Off: work pauses and you’re told why (for example, your plan’s limit was reached). Every switch is logged below.
          </span>
        </span>
      </label>
      <label className={`flex items-start gap-3 text-sm ${settings.allow_fallback ? "" : "opacity-50"}`}>
        <input
          type="checkbox"
          checked={settings.allow_paid_fallback}
          disabled={!settings.allow_fallback}
          onChange={(e) => onChange({ ...settings, allow_paid_fallback: e.target.checked })}
          className="mt-0.5 size-4 rounded border-slate-300 text-indigo-600"
        />
        <span>
          <span className="font-medium text-slate-800">Allow switching from my plan to a pay-per-use API key</span>
          <span className="block text-slate-500">
            Off by default. Without this, a subscription or local provider never falls back to a paid API key, so you’re
            never billed unexpectedly. Your daily and monthly limits still apply.
          </span>
        </span>
      </label>
    </section>
  );
}

function Attempts({ attempts }: { attempts: Attempt[] }) {
  return (
    <ol className="space-y-1 text-sm">
      {attempts.map((a, i) => (
        <li key={i} className="text-slate-600">
          {i + 1}. <span className="font-medium">{a.provider}</span>: {OUTCOME_LABELS[a.outcome] ?? a.outcome}
        </li>
      ))}
    </ol>
  );
}

function TestRunPanel({ onDone }: { onDone: () => void }) {
  const [result, setResult] = useState<TestRun | null>(null);
  const [failure, setFailure] = useState<{ message: string; attempts: Attempt[] } | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setResult(null);
    setFailure(null);
    try {
      setResult(await api<TestRun>("/ai/test-run", { method: "POST" }));
    } catch (e) {
      const attempts = (e instanceof ApiError && Array.isArray(e.data?.attempts) ? e.data.attempts : []) as Attempt[];
      setFailure({ message: e instanceof Error ? e.message : "Test failed.", attempts });
    } finally {
      setBusy(false);
      onDone();
    }
  }

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
            <FlaskConical className="size-4" aria-hidden /> Try it
          </h2>
          <p className="text-sm text-slate-500">
            Sends one tiny request through your providers in order, following your fallback rules. Uses a few tokens.
          </p>
        </div>
        <button type="button" onClick={run} disabled={busy} className="rounded-md bg-slate-800 px-4 py-2 text-sm font-medium text-white hover:bg-slate-700 disabled:opacity-60">
          {busy ? "Running…" : "Run test request"}
        </button>
      </div>
      {result && (
        <div className="space-y-2 rounded-lg bg-emerald-50 p-3 text-sm">
          <p className="font-medium text-emerald-800">
            Answered by {result.provider}
            {result.model ? ` (${result.model})` : ""} in {(result.latency_ms / 1000).toFixed(1)}s
          </p>
          <p className="text-emerald-900">{String(result.output.message ?? "")}</p>
          {result.attempts.length > 1 && <Attempts attempts={result.attempts} />}
        </div>
      )}
      {failure && (
        <div className="space-y-2 rounded-lg bg-rose-50 p-3 text-sm">
          <p className="font-medium text-rose-800">{failure.message}</p>
          <Attempts attempts={failure.attempts} />
        </div>
      )}
    </section>
  );
}

function UsagePanel({ usage, providers }: { usage: Usage; providers: Provider[] }) {
  const label = (kind: string) => providers.find((p) => p.kind === kind)?.label ?? kind;
  const fmt = (n: number | null) => (n === null ? "—" : n.toLocaleString());
  return (
    <section className="space-y-3">
      <h2 className="text-sm font-semibold text-slate-800">Usage</h2>
      <p className="text-xs text-slate-500">
        Counts what providers report. Plan limits for Claude Code and Codex aren’t exposed, so they show as unavailable.
      </p>
      {usage.providers.length === 0 ? (
        <p className="text-sm text-slate-500">No AI requests yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-xs text-slate-500">
              <tr>
                <th className="p-3 font-medium">Provider</th>
                <th className="p-3 font-medium">Today</th>
                <th className="p-3 font-medium">Errors today</th>
                <th className="p-3 font-medium">This month</th>
                <th className="p-3 font-medium">Tokens in / out (month)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {usage.providers.map((u) => (
                <tr key={u.provider}>
                  <td className="p-3 font-medium text-slate-800">{label(u.provider)}</td>
                  <td className="p-3">{u.requests_today}</td>
                  <td className="p-3">{u.errors_today}</td>
                  <td className="p-3">{u.requests_month}</td>
                  <td className="p-3">{fmt(u.input_tokens_month)} / {fmt(u.output_tokens_month)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {usage.switches.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <h3 className="mb-2 text-sm font-semibold text-slate-800">Provider switches</h3>
          <ul className="space-y-1 text-sm text-slate-600">
            {usage.switches.map((s, i) => (
              <li key={i}>
                {new Date(s.created_at).toLocaleString()}: {label(s.from_provider)} → {label(s.to_provider)} (
                {OUTCOME_LABELS[s.reason] ?? s.reason}, task “{s.task}”)
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
