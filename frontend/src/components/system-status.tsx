"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { getSystemInfo, type SystemInfo } from "@/lib/api";

type State =
  | { kind: "loading" }
  | { kind: "ok"; info: SystemInfo }
  | { kind: "error"; message: string };

const COMPONENT_LABELS: Record<string, string> = {
  api: "Backend API",
  database: "Database",
  task_queue: "Task queue",
  ai_providers: "AI providers",
  email: "Email",
};

const SETUP_LINKS: Record<string, string> = {
  task_queue: "/automation",
  ai_providers: "/providers",
  email: "/email",
};

function StatusDot({ status }: { status: string }) {
  const healthy = ["ok", "configured", "connected"].includes(status);
  const color =
    healthy ? "bg-emerald-500" : status === "unavailable" ? "bg-rose-500" : "bg-amber-500";
  return <span className={`size-2 rounded-full ${color}`} aria-hidden />;
}

function statusText(status: string) {
  if (status === "ok") return "Operational";
  if (status === "not_configured") return "Not configured";
  if (status === "reconnect") return "Reconnect required";
  if (status === "offline") return "Worker offline";
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function SystemStatus() {
  const [state, setState] = useState<State>({ kind: "loading" });

  const load = useCallback(async (signal?: AbortSignal) => {
    setState({ kind: "loading" });
    try {
      setState({ kind: "ok", info: await getSystemInfo(signal) });
    } catch (err) {
      if (signal?.aborted) return;
      setState({ kind: "error", message: err instanceof Error ? err.message : "Unknown error" });
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // Fetching on mount is this component's whole job.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load(controller.signal);
    return () => controller.abort();
  }, [load]);

  return (
    <section className="rounded-xl border border-slate-200 bg-white">
      <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
        <h2 className="text-sm font-semibold text-slate-900">System status</h2>
        <button
          type="button"
          onClick={() => load()}
          className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs text-slate-500 hover:bg-slate-50 hover:text-slate-900"
        >
          <RefreshCw className={`size-3.5 ${state.kind === "loading" ? "animate-spin" : ""}`} aria-hidden />
          Refresh
        </button>
      </div>

      <div className="px-5 py-4" aria-live="polite">
        {state.kind === "loading" && <p className="text-sm text-slate-500">Checking backend…</p>}

        {state.kind === "error" && (
          <div className="rounded-md bg-rose-50 px-4 py-3 text-sm text-rose-700">
            <p className="font-medium">Can’t reach the backend</p>
            <p className="mt-1 text-rose-600">
              Start it with <code className="rounded bg-rose-100 px-1">uvicorn app.main:app --reload</code> in{" "}
              <code className="rounded bg-rose-100 px-1">backend/</code>. ({state.message})
            </p>
          </div>
        )}

        {state.kind === "ok" && (
          <ul className="divide-y divide-slate-100">
            {Object.entries(state.info.components).map(([key, status]) => (
              <li key={key} className="flex items-center justify-between py-2.5 text-sm">
                <span className="text-slate-700">{SETUP_LINKS[key] ? (
                    <Link className="hover:underline" href={SETUP_LINKS[key]}>{COMPONENT_LABELS[key]}</Link>
                  ) : COMPONENT_LABELS[key] ?? key}</span>
                <span className="inline-flex items-center gap-2 text-slate-500">
                  <StatusDot status={status} />
                  {statusText(status)}
                </span>
              </li>
            ))}
            <li className="flex items-center justify-between py-2.5 text-sm">
              <span className="text-slate-700">API version</span>
              <span className="font-mono text-xs text-slate-500">
                {state.info.version} · {state.info.environment}
              </span>
            </li>
          </ul>
        )}
      </div>
    </section>
  );
}
