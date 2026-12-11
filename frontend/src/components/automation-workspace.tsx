"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Pause, Play } from "lucide-react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";

type AutomationSettings = {
  enabled: boolean;
  discovery_interval_hours: number;
  auto_ai_score: boolean;
  ai_daily_limit: number;
  prepare_drafts: boolean;
  drafts_daily_limit: number;
  submissions_daily_limit: number;
  operating_mode: Mode;
  mode_changed_at: string | null;
  paused: boolean;
  paused_at: string | null;
  next_discovery_at: string | null;
};

type AutomationStatus = {
  settings: AutomationSettings;
  worker_online: boolean;
  worker_last_seen: string | null;
  globally_paused: boolean;
  operating_mode: Mode;
  max_operating_mode: Mode;
  submissions_today: number;
  task_counts: Record<string, number>;
};

type Mode = "dry_run" | "review" | "autonomous";
const MODES: { value: Mode; label: string; text: string }[] = [
  { value: "dry_run", label: "Dry run", text: "Prepare and preview applications. Nothing is ever submitted." },
  { value: "review", label: "Review", text: "You press Submit on each reviewed preview." },
  { value: "autonomous", label: "Autonomous", text: "Eligible drafts with a clean preview are submitted for you, within the daily limit." },
];
const RANK: Record<Mode, number> = { dry_run: 0, review: 1, autonomous: 2 };

function ModeSection({ status, onChanged }: { status: AutomationStatus; onChanged: () => void }) {
  const { withReauth, dialog } = useReauth();
  const [choice, setChoice] = useState<Mode>(status.settings.operating_mode);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await withReauth(() =>
        api("/automation/mode", { method: "PUT", body: JSON.stringify({ mode: choice, acknowledge_autonomous: ack }) }),
      );
      setMessage("Mode saved.");
      window.dispatchEvent(new Event("jobapplier:mode"));
      onChanged();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Couldn’t change the mode.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="font-semibold text-slate-900">Operating mode</h2>
      <fieldset className="space-y-2">
        <legend className="sr-only">Operating mode</legend>
        {MODES.map((m) => {
          const allowed = RANK[m.value] <= RANK[status.max_operating_mode];
          return (
            <label key={m.value} className={`flex gap-2 text-sm ${allowed ? "text-slate-900" : "text-slate-400"}`}>
              <input type="radio" name="mode" value={m.value} checked={choice === m.value} disabled={!allowed}
                onChange={() => setChoice(m.value)} />
              <span><span className="font-medium">{m.label}</span> — {m.text}
                {!allowed && " (not allowed on this server)"}</span>
            </label>
          );
        })}
      </fieldset>
      {choice === "autonomous" && (
        <label className="flex gap-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
          I understand drafts will be submitted without asking me each time, up to my daily submission limit.
        </label>
      )}
      <p className="text-xs text-slate-600">
        Submissions go only to the local practice portal in this build. Changing the mode asks for your password.
        {status.submissions_today > 0 && ` Submitted today: ${status.submissions_today}.`}
      </p>
      <div className="flex items-center gap-3">
        <button type="submit" className={buttonStyle} disabled={busy || (choice === "autonomous" && !ack)}>
          {busy ? "Saving…" : "Save mode"}
        </button>
        {message && <p role="status" className="text-sm text-slate-700">{message}</p>}
      </div>
      {dialog}
    </form>
  );
}

type TaskRun = {
  id: string;
  kind: string;
  state: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  attempts: number;
  max_attempts: number;
  scheduled_for: string;
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown> | null;
  last_error: string | null;
  created_at: string;
};

const KIND_LABEL: Record<string, string> = {
  discover: "Discover jobs",
  match: "Match jobs",
  ai_score: "AI score",
  prepare_draft: "Prepare draft",
  daily_report: "Daily report",
  urgent_alert: "Urgent alert",
  email_sync: "Check mailboxes",
};

const STATE_STYLE: Record<TaskRun["state"], string> = {
  queued: "bg-slate-100 text-slate-700",
  running: "bg-sky-100 text-sky-800",
  succeeded: "bg-emerald-100 text-emerald-800",
  failed: "bg-rose-100 text-rose-800",
  cancelled: "bg-slate-100 text-slate-500",
};

const buttonStyle =
  "rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50";
const numberStyle = "mt-1 block w-24 rounded-md border border-slate-300 px-2 py-1 text-sm";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

function summary(task: TaskRun): string {
  if (task.last_error) return task.last_error;
  const r = task.result;
  if (!r) return "";
  if (task.kind === "discover") return `${r.sources} source(s), ${r.new_jobs} new job(s)`;
  if (task.kind === "match")
    return `${r.matches_updated} updated · ${r.ai_scores_queued} AI · ${r.drafts_queued} draft(s) queued`;
  if (task.kind === "ai_score") return `Score ${r.score}`;
  if (task.kind === "prepare_draft") return `Draft ${String(r.status).replace("_", " ")}`;
  return "";
}

function SettingsForm({ initial, onSaved }: { initial: AutomationSettings; onSaved: () => void }) {
  const [form, setForm] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const set = <K extends keyof AutomationSettings>(key: K, value: AutomationSettings[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await api("/automation/settings", {
        method: "PUT",
        body: JSON.stringify({
          enabled: form.enabled,
          discovery_interval_hours: form.discovery_interval_hours,
          auto_ai_score: form.auto_ai_score,
          ai_daily_limit: form.ai_daily_limit,
          prepare_drafts: form.prepare_drafts,
          drafts_daily_limit: form.drafts_daily_limit,
          submissions_daily_limit: form.submissions_daily_limit,
        }),
      });
      setMessage("Saved.");
      onSaved();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Couldn’t save the settings.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
      <h2 className="font-semibold text-slate-900">Schedule and limits</h2>
      <label className="flex items-center gap-2 text-sm font-medium text-slate-900">
        <input type="checkbox" checked={form.enabled} onChange={(e) => set("enabled", e.target.checked)} />
        Run automation in the background
      </label>
      <label className="block text-sm text-slate-700">
        Check followed job sources every (hours)
        <input
          type="number" min={1} max={48} required className={numberStyle}
          value={form.discovery_interval_hours}
          onChange={(e) => set("discovery_interval_hours", Number(e.target.value))}
        />
      </label>
      <fieldset className="space-y-2">
        <label className="flex items-center gap-2 text-sm text-slate-900">
          <input type="checkbox" checked={form.auto_ai_score} onChange={(e) => set("auto_ai_score", e.target.checked)} />
          AI-score recommended jobs
        </label>
        <p className="text-xs text-slate-600">
          Uses your enabled AI providers in their configured order. Paid API fallback stays off unless you allowed it on
          the AI Providers page.
        </p>
        <label className="block text-sm text-slate-700">
          AI scores per day
          <input
            type="number" min={0} max={100} required className={numberStyle}
            value={form.ai_daily_limit} onChange={(e) => set("ai_daily_limit", Number(e.target.value))}
          />
        </label>
      </fieldset>
      <fieldset className="space-y-2">
        <label className="flex items-center gap-2 text-sm text-slate-900">
          <input type="checkbox" checked={form.prepare_drafts} onChange={(e) => set("prepare_drafts", e.target.checked)} />
          Prepare application drafts for eligible matches
        </label>
        <p className="text-xs text-slate-600">
          Drafts use eligible postings with a verified date in the last 24 hours. In Autonomous mode, clean previews are submitted to the
          practice portal; otherwise they wait for your review.
        </p>
        <label className="block text-sm text-slate-700">
          Drafts per day
          <input
            type="number" min={0} max={25} required className={numberStyle}
            value={form.drafts_daily_limit} onChange={(e) => set("drafts_daily_limit", Number(e.target.value))}
          />
        </label>
        <label className="block text-sm text-slate-700">
          Submissions per day (Review and Autonomous)
          <input
            type="number" min={0} max={10} required className={numberStyle}
            value={form.submissions_daily_limit} onChange={(e) => set("submissions_daily_limit", Number(e.target.value))}
          />
        </label>
      </fieldset>
      <div className="flex items-center gap-3">
        <button type="submit" className={buttonStyle} disabled={busy}>{busy ? "Saving…" : "Save settings"}</button>
        {message && <p role="status" className="text-sm text-slate-700">{message}</p>}
      </div>
    </form>
  );
}

export function AutomationWorkspace() {
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [tasks, setTasks] = useState<TaskRun[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const [refresh, setRefresh] = useState(0);
  const load = useCallback(() => setRefresh((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    const fetchAll = () =>
      Promise.all([
        api<AutomationStatus>("/automation/status", { signal: controller.signal }),
        api<TaskRun[]>("/automation/tasks?limit=50", { signal: controller.signal }),
      ])
        .then(([s, t]) => {
          setStatus(s);
          setTasks(t);
          setError("");
        })
        .catch((err: Error) => {
          if (!controller.signal.aborted) setError(err.message);
        });
    void fetchAll();
    const timer = setInterval(fetchAll, 10000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [refresh]);

  async function act(path: string) {
    setBusy(true);
    setNotice("");
    try {
      const res = await api<{ message?: string }>(path, { method: "POST" });
      if (res.message) setNotice(res.message);
      load();
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "That didn’t work.");
    } finally {
      setBusy(false);
    }
  }

  if (!status) {
    return error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : <p role="status">Loading automation…</p>;
  }

  const paused = status.settings.paused;
  return (
    <div className="space-y-6">
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}

      <section
        aria-label="Emergency pause"
        className={`flex flex-wrap items-center justify-between gap-4 rounded-xl border p-5 ${
          paused ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-white"
        }`}
      >
        <div>
          <h2 className="font-semibold text-slate-900">{paused ? "Automation is paused" : "Emergency pause"}</h2>
          <p className="text-sm text-slate-700">
            {paused
              ? `Paused ${when(status.settings.paused_at)}. Queued tasks wait; nothing new starts.`
              : "Stops every background task for your account at its next step."}
          </p>
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={() => act(paused ? "/automation/resume" : "/automation/pause")}
          className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold text-white disabled:opacity-50 ${
            paused ? "bg-emerald-600 hover:bg-emerald-700" : "bg-rose-600 hover:bg-rose-700"
          }`}
        >
          {paused ? <Play className="size-4" aria-hidden /> : <Pause className="size-4" aria-hidden />}
          {paused ? "Resume automation" : "Pause all automation"}
        </button>
      </section>

      <section className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs uppercase tracking-wide text-slate-500">Worker</p>
          <p className={`font-semibold ${status.worker_online ? "text-emerald-700" : "text-slate-700"}`}>
            {status.worker_online ? "Online" : "Not running"}
          </p>
          <p className="text-xs text-slate-600">Last seen {when(status.worker_last_seen)}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs uppercase tracking-wide text-slate-500">Operating mode</p>
          <p className="font-semibold text-slate-900">{MODES.find((m) => m.value === status.operating_mode)?.label}</p>
          <p className="text-xs text-slate-600">Set below. Only the practice portal receives submissions.</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs uppercase tracking-wide text-slate-500">Next discovery</p>
          <p className="font-semibold text-slate-900">
            {status.settings.enabled ? when(status.settings.next_discovery_at) : "Off"}
          </p>
          <button type="button" className={`${buttonStyle} mt-2`} disabled={busy || paused} onClick={() => act("/automation/run-now")}>
            Run now
          </button>
        </div>
      </section>

      {status.globally_paused && (
        <p role="status" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          The server has <code>AUTOMATION_PAUSED=true</code>: no worker runs tasks until it is turned off.
        </p>
      )}
      {!status.worker_online && (
        <p className="rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          Start the worker on this computer from the <code>backend</code> folder:{" "}
          <code>.venv\Scripts\python -m app.worker</code>
        </p>
      )}
      {notice && <p role="status" className="text-sm text-slate-700">{notice}</p>}

      <ModeSection key={`mode-${status.settings.operating_mode}`} status={status} onChanged={load} />

      <SettingsForm key={JSON.stringify(status.settings)} initial={status.settings} onSaved={load} />

      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="mb-3 font-semibold text-slate-900">Recent tasks</h2>
        {tasks.length === 0 ? (
          <p className="text-sm text-slate-700">No tasks yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs uppercase text-slate-500">
                <tr>
                  <th className="py-2 pr-4">Task</th>
                  <th className="py-2 pr-4">State</th>
                  <th className="py-2 pr-4">Created</th>
                  <th className="py-2 pr-4">Attempts</th>
                  <th className="py-2">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {tasks.map((task) => (
                  <tr key={task.id}>
                    <td className="py-2 pr-4 font-medium text-slate-900">{KIND_LABEL[task.kind] ?? task.kind}</td>
                    <td className="py-2 pr-4">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATE_STYLE[task.state]}`}>{task.state}</span>
                    </td>
                    <td className="py-2 pr-4 text-slate-700">{when(task.created_at)}</td>
                    <td className="py-2 pr-4 text-slate-700">{task.attempts}/{task.max_attempts}</td>
                    <td className="py-2 text-slate-700">{summary(task)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
