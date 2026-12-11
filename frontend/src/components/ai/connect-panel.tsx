"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Circle, Loader2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { AISettings, CheckResult, Provider } from "@/lib/ai";

const ACCOUNTS = [
  { kind: "claude_code", name: "Claude", plan: "your Claude plan" },
  { kind: "codex", name: "ChatGPT", plan: "your ChatGPT plan" },
] as const;
type Kind = (typeof ACCOUNTS)[number]["kind"];
type State = "checking" | "connected" | "signed_out" | "waiting" | "not_installed" | "unavailable" | "error";

const POLL_MS = 3000;
const REQUEST_TIMEOUT_MS = 40_000;
const POLL_LIMIT_MS = 5 * 60 * 1000;

type Loaded = { byKind: Record<string, Provider>; settings: AISettings };

async function load(): Promise<Loaded> {
  const options = { signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS) };
  const [list, settings] = await Promise.all([
    api<Provider[]>("/ai/providers", options),
    api<AISettings>("/ai/settings", options),
  ]);
  return { byKind: Object.fromEntries(list.map((p) => [p.kind, p])), settings };
}

function providerRequest(kind: Kind, action: "check" | "connect") {
  return api<CheckResult>(`/ai/providers/${kind}/${action}`, {
    method: "POST",
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
}

/**
 * The simple AI setup: log in to Claude or ChatGPT with their own sign-in, and choose how
 * much of the daily AI budget JobApplier may use. Everything else lives under Advanced.
 */
export function ConnectPanel({ onChanged }: { onChanged: () => void }) {
  const [providers, setProviders] = useState<Record<string, Provider>>({});
  const [states, setStates] = useState<Record<Kind, State>>({ claude_code: "checking", codex: "checking" });
  const [details, setDetails] = useState<Record<string, string | null>>({});
  const [settings, setSettings] = useState<AISettings | null>(null);
  const [percent, setPercent] = useState(100);
  const [error, setError] = useState<string | null>(null);
  const polls = useRef<Record<string, ReturnType<typeof setInterval>>>({});

  const setState = (kind: Kind, state: State, detail?: string | null) => {
    setStates((s) => ({ ...s, [kind]: state }));
    if (detail !== undefined) setDetails((d) => ({ ...d, [kind]: detail }));
  };

  const apply = useCallback(({ byKind, settings: s }: Loaded) => {
    setProviders(byKind);
    setSettings(s);
    setPercent(s.daily_budget_percent);
    for (const { kind } of ACCOUNTS) {
      const p = byKind[kind];
      if (!p?.available) {
        setState(kind, "unavailable");
        continue;
      }
      providerRequest(kind, "check")
        .then((r) => {
          if (r.status === "not_installed") setState(kind, "not_installed", p.setup);
          else if (r.status === "connected" && p.config?.enabled) setState(kind, "connected", r.detail);
          else if (r.status === "connected" || r.status === "auth_required") {
            setState(kind, "signed_out", r.detail);
          } else setState(kind, "error", r.detail ?? "Could not check the sign-in.");
        })
        .catch(() => setState(kind, "error", "Couldn’t check the sign-in."));
    }
  }, []);

  const refresh = useCallback(() => load().then(apply), [apply]);

  useEffect(() => {
    load()
      .then(apply)
      .catch((e) => {
        setError(e instanceof Error ? e.message : "Couldn’t load AI settings.");
        for (const { kind } of ACCOUNTS) setState(kind, "error", "Try signing in again.");
      });
    const timers = polls.current;
    return () => Object.values(timers).forEach(clearInterval);
  }, [apply]);

  async function logIn(kind: Kind) {
    setError(null);
    setState(kind, "waiting", null);
    try {
      const r = await providerRequest(kind, "connect");
      if (r.status === "connected") {
        setState(kind, "connected", r.detail);
        onChanged();
        return;
      }
      if (r.status === "not_installed") {
        setState(kind, "not_installed", r.detail);
        return;
      }
      if (r.status !== "login_started") {
        setState(kind, "error", r.detail ?? "Could not start the sign-in.");
        return;
      }
      setState(kind, "waiting", r.detail);
      clearInterval(polls.current[kind]);
      const deadline = AbortSignal.timeout(POLL_LIMIT_MS);
      let checking = false;
      const timer = setInterval(async () => {
        if (checking) return;
        if (deadline.aborted) {
          clearInterval(timer);
          setState(kind, "signed_out", "Sign-in wasn’t finished. Try again.");
          return;
        }
        checking = true;
        try {
          const check = await providerRequest(kind, "check");
          if (check.status === "auth_required") return;
          clearInterval(timer);
          if (check.status !== "connected") {
            setState(kind, "error", check.detail ?? "Could not check the sign-in.");
            return;
          }
          const done = await providerRequest(kind, "connect");
          setState(kind, done.status === "connected" ? "connected" : "error", done.detail);
          onChanged();
        } catch (e) {
          clearInterval(timer);
          setState(kind, "error", e instanceof ApiError ? e.message : "Could not finish signing in.");
        } finally {
          checking = false;
        }
      }, POLL_MS);
      polls.current[kind] = timer;
    } catch (e) {
      setState(kind, "error", e instanceof ApiError ? e.message : "Couldn’t start the sign-in.");
    }
  }

  async function disconnect(kind: Kind) {
    const config = providers[kind]?.config;
    try {
      await api(`/ai/providers/${kind}`, {
        method: "PUT",
        body: JSON.stringify({
          enabled: false,
          model: config?.model ?? null,
          daily_request_limit: config?.daily_request_limit ?? null,
          monthly_token_limit: config?.monthly_token_limit ?? null,
        }),
      });
      await refresh();
      onChanged();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t disconnect.");
    }
  }

  async function saveBudget(value: number) {
    if (!settings || value === settings.daily_budget_percent) return;
    try {
      const saved = await api<AISettings>("/ai/settings", {
        method: "PUT",
        body: JSON.stringify({
          allow_fallback: settings.allow_fallback,
          allow_paid_fallback: settings.allow_paid_fallback,
          daily_budget_percent: value,
        }),
      });
      setSettings(saved);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t save the usage limit.");
    }
  }

  const fullBudget = settings ? Math.round((settings.daily_request_cap * 100) / settings.daily_budget_percent) : 0;
  const capFor = (p: number) => Math.max(1, Math.floor((fullBudget * p) / 100));

  return (
    <section className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2">
        {ACCOUNTS.map(({ kind, name, plan }) => {
          const state = states[kind];
          return (
            <div key={kind} className="rounded-xl border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-base font-semibold text-slate-900">{name}</h2>
                <StatusBadge state={state} />
              </div>
              <p className="mt-1 text-sm text-slate-600">
                Uses {plan}. You sign in on {name === "Claude" ? "Anthropic’s" : "OpenAI’s"} own page; JobApplier never sees your password.
              </p>
              {details[kind] && <p className="mt-2 text-xs text-slate-500">{details[kind]}</p>}
              <div className="mt-4">
                {state === "connected" ? (
                  <button type="button" onClick={() => disconnect(kind)} className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
                    Disconnect
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => logIn(kind)}
                    disabled={state === "checking" || state === "waiting" || state === "unavailable"}
                    className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    {state === "waiting" && <Loader2 className="size-4 animate-spin" aria-hidden />}
                    {state === "waiting" ? "Waiting for sign-in…" : `Log in with ${name}`}
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {settings && (
        <div className="rounded-xl border border-slate-200 bg-white p-5">
          <label htmlFor="ai-budget" className="text-base font-semibold text-slate-900">
            How much AI can JobApplier use each day?
          </label>
          <div className="mt-3 flex items-center gap-4">
            <input
              id="ai-budget"
              type="range"
              min={10}
              max={100}
              step={10}
              value={percent}
              onChange={(e) => setPercent(Number(e.target.value))}
              onPointerUp={() => saveBudget(percent)}
              onKeyUp={() => saveBudget(percent)}
              onBlur={() => saveBudget(percent)}
              className="w-full accent-indigo-600"
            />
            <span className="w-14 text-right text-lg font-semibold tabular-nums text-slate-900">{percent}%</span>
          </div>
          <p className="mt-2 text-sm text-slate-600">
            Up to <span className="font-medium">{capFor(percent)}</span> AI requests a day (100% = {fullBudget}). Used today:{" "}
            {settings.requests_today} of {settings.daily_request_cap}. Resets at midnight UTC.
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Lower this to keep more of your plan for your own use. Your plan’s own limits still apply.
          </p>
        </div>
      )}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </section>
  );
}

function StatusBadge({ state }: { state: State }) {
  const map: Record<State, { text: string; tone: string }> = {
    checking: { text: "Checking…", tone: "text-slate-500" },
    connected: { text: "Connected", tone: "text-emerald-700" },
    signed_out: { text: "Not connected", tone: "text-slate-500" },
    waiting: { text: "Signing in…", tone: "text-amber-700" },
    not_installed: { text: "Not installed", tone: "text-rose-700" },
    unavailable: { text: "Not available here", tone: "text-slate-500" },
    error: { text: "Problem", tone: "text-rose-700" },
  };
  const { text, tone } = map[state];
  const Icon = state === "connected" ? CheckCircle2 : Circle;
  return (
    <span className={`inline-flex items-center gap-1 text-sm font-medium ${tone}`}>
      <Icon className="size-4" aria-hidden />
      {text}
    </span>
  );
}
