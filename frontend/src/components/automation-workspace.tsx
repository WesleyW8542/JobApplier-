"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";
import { APPLICATION_STATUS, type Application } from "@/lib/applications";

type Mode = "dry_run" | "review" | "autonomous";

type AutomationSettings = {
  enabled: boolean;
  discovery_interval_minutes: number;
  auto_ai_score: boolean;
  ai_daily_limit: number;
  prepare_drafts: boolean;
  application_instructions?: string[];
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
  employer_submission: boolean;
  operating_mode: Mode;
  max_operating_mode: Mode;
  submissions_today: number;
  task_counts: Record<string, number>;
};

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

const RANK: Record<Mode, number> = { dry_run: 0, review: 1, autonomous: 2 };

const KIND_LABEL: Record<string, string> = {
  discover: "Find new jobs",
  match: "Match jobs",
  ai_score: "AI score",
  relevance: "Check role relevance",
  prepare_draft: "Fill application",
  submit_application: "Send application",
  daily_report: "Daily report",
  urgent_alert: "Alert",
  email_sync: "Check mailboxes",
};

const STATE_STYLE: Record<TaskRun["state"], string> = {
  queued: "bg-slate-100 text-slate-700",
  running: "bg-sky-100 text-sky-800",
  succeeded: "bg-emerald-100 text-emerald-800",
  failed: "bg-rose-100 text-rose-800",
  cancelled: "bg-slate-100 text-slate-500",
};

const card = "rounded-2xl border border-slate-200 bg-white p-6";
const quietButton =
  "rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50";
const numberStyle = "mt-1 block w-24 rounded-md border border-slate-300 px-2 py-1 text-sm";

const every = (minutes: number) =>
  minutes === 60 ? "hour" : minutes % 60 === 0 ? `${minutes / 60} hours` : `${minutes} minutes`;
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");
const time = (iso: string | null) =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "—";

function summary(task: TaskRun): string {
  if (task.last_error) return task.last_error;
  const r = task.result;
  if (!r) return "";
  if (task.kind === "discover") return `${r.new_jobs} new job(s)`;
  if (task.kind === "match") return `${r.drafts_queued} application(s) started`;
  if (task.kind === "relevance") return `${r.checked} checked, ${r.relevant} relevant`;
  if (task.kind === "ai_score") return `Score ${r.score}`;
  if (task.kind === "prepare_draft") return APPLICATION_STATUS[r.status as Application["status"]] ?? "";
  return "";
}

function lastCheck(tasks: TaskRun[]): string | null {
  const discover = tasks.find((t) => t.kind === "discover" && t.state === "succeeded");
  if (!discover) return null;
  const started = tasks
    .filter((t) => (t.kind === "match" || t.kind === "relevance") && t.state === "succeeded")
    .filter((t) => (t.finished_at ?? "") >= (discover.finished_at ?? ""))
    .reduce((sum, t) => sum + Number(t.result?.drafts_queued ?? 0), 0);
  return `Last check ${time(discover.finished_at)}: ${Number(discover.result?.new_jobs ?? 0)} new job(s), ${started} application(s) started.`;
}

// ---- auto-apply ---------------------------------------------------------------------------

function AutoApply({ status, tasks, onChange }: {
  status: AutomationStatus;
  tasks: TaskRun[];
  onChange: (message: string) => void;
}) {
  const { withReauth, dialog } = useReauth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const on = status.settings.enabled && status.settings.prepare_drafts;
  const mode = status.operating_mode;
  const blocked = status.settings.paused || status.globally_paused || mode === "dry_run";

  async function toggle() {
    setBusy(true);
    setError("");
    try {
      const result = on
        ? await api<{ message: string }>("/automation/stop", { method: "POST" })
        : await api<{ message: string }>("/automation/start", {
            method: "POST",
            body: JSON.stringify({ application_instructions: status.settings.application_instructions ?? [] }),
          });
      onChange(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn’t work.");
    } finally {
      setBusy(false);
    }
  }

  async function choose(next: Mode) {
    if (next === mode) return;
    const autonomous = next === "autonomous";
    if (autonomous && !window.confirm(
      "Send applications automatically?\n\nGreenhouse, Lever and Ashby applications go to employers without asking you. " +
      "Other employer sites still wait for your Submit. Your daily limit applies.",
    )) return;
    setBusy(true);
    setError("");
    try {
      await withReauth(() =>
        api("/automation/mode", { method: "PUT", body: JSON.stringify({ mode: next, acknowledge_autonomous: autonomous }) }),
      );
      window.dispatchEvent(new Event("jobapplier:mode"));
      onChange("Mode saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t change the mode.");
    } finally {
      setBusy(false);
    }
  }

  const options: { value: Mode; label: string; hint: string }[] = [
    { value: "review", label: "I approve each", hint: "You press Submit on every application." },
    { value: "autonomous", label: "Send automatically", hint: "Greenhouse, Lever and Ashby send on their own." },
  ];

  return (
    <section aria-labelledby="auto-apply-title" className={card}>
      <div className="flex items-start justify-between gap-6">
        <div>
          <h2 id="auto-apply-title" className="text-xl font-semibold text-slate-900">Auto-apply</h2>
          <p className="mt-1 text-sm text-slate-600">
            {on
              ? `On · watching for new roles every ${every(status.settings.discovery_interval_minutes)}. Next check ${time(status.settings.next_discovery_at)}.`
              : mode === "dry_run"
                ? "Choose how applications are sent below, then turn it on."
                : "Off · turn it on to apply to new roles in your field as they're posted."}
          </p>
          {on && lastCheck(tasks) && <p className="mt-1 text-xs text-slate-500">{lastCheck(tasks)}</p>}
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-label="Auto-apply"
          onClick={() => void toggle()}
          disabled={busy || (!on && blocked)}
          className={`relative inline-flex h-9 w-16 shrink-0 items-center rounded-full transition disabled:opacity-50 ${on ? "bg-emerald-600" : "bg-slate-300"}`}
        >
          <span className={`inline-block size-7 rounded-full bg-white shadow transition ${on ? "translate-x-8" : "translate-x-1"}`} />
        </button>
      </div>

      <fieldset className="mt-5" disabled={busy}>
        <legend className="mb-2 text-sm font-medium text-slate-900">When an application is ready</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {options.map((o) => {
            const allowed = RANK[o.value] <= RANK[status.max_operating_mode];
            const selected = mode === o.value;
            return (
              <button
                key={o.value}
                type="button"
                aria-pressed={selected}
                disabled={!allowed}
                onClick={() => void choose(o.value)}
                className={`rounded-xl border p-3 text-left transition disabled:opacity-40 ${
                  selected ? "border-indigo-500 bg-indigo-50 ring-1 ring-indigo-500" : "border-slate-200 hover:bg-slate-50"
                }`}
              >
                <span className="block text-sm font-semibold text-slate-900">{o.label}</span>
                <span className="block text-xs text-slate-600">{o.hint}</span>
              </button>
            );
          })}
        </div>
        <p className="mt-2 text-xs text-slate-500">
          {status.employer_submission ? "Applications go to real employers." : "Applications go to the practice portal."}
          {" "}Other employer sites always wait for your Submit. Changing this asks for your password.
        </p>
      </fieldset>
      {status.settings.paused && (
        <p className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Automation is paused. Resume it under More settings.</p>
      )}
      {!status.worker_online && (
        <p className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          The background worker isn&apos;t running, so nothing will happen. Start it from the <code>backend</code> folder:{" "}
          <code>.venv\Scripts\python -m app.worker</code>
        </p>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-rose-700">{error}</p>}
      {dialog}
    </section>
  );
}

// ---- activity ------------------------------------------------------------------------------

const IN_PROGRESS = new Set<Application["status"]>([
  "draft", "ready_to_resume", "submitting", "filling", "confirming",
]);
const NEEDS_YOU = new Set<Application["status"]>([
  "preview_ready", "needs_review", "awaiting_answers", "needs_action", "manual_only", "preview_failed", "submit_failed",
  "submission_unverified",
]);

function statusStyle(status: Application["status"]): string {
  if (status === "submitted") return "bg-emerald-100 text-emerald-800";
  if (IN_PROGRESS.has(status)) return "bg-sky-100 text-sky-800";
  if (status === "preview_failed" || status === "submit_failed") return "bg-rose-100 text-rose-800";
  if (NEEDS_YOU.has(status)) return "bg-amber-100 text-amber-900";
  return "bg-slate-100 text-slate-700";
}

function Activity({ applications, tasks, on, next }: {
  applications: Application[];
  tasks: TaskRun[];
  on: boolean;
  next: string | null;
}) {
  const running = tasks.filter((t) => t.state === "running");
  const active = applications.filter((a) => IN_PROGRESS.has(a.status));
  const searching = running.some((t) => t.kind === "discover" || t.kind === "match" || t.kind === "relevance");
  const filling = running.some((t) => t.kind === "prepare_draft");
  const waiting = applications.filter((a) => NEEDS_YOU.has(a.status)).length;

  let now: string;
  if (active.length) {
    now = active
      .map((a) => `${a.status === "draft" || a.status === "ready_to_resume" ? "Filling" : "Sending"} ${a.title} at ${a.company}…`)
      .join(" ");
  } else if (filling) now = "Opening an employer form…";
  else if (searching) now = "Looking for new roles in your field…";
  else if (on) now = `Waiting for new roles. Next check ${time(next)}.`;
  else now = "Auto-apply is off.";

  return (
    <section aria-labelledby="activity-title" className={card}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="activity-title" className="text-lg font-semibold text-slate-900">Applications</h2>
        <Link href="/applications" className="text-sm font-medium text-indigo-700 hover:underline">See all</Link>
      </div>
      <p role="status" className="mt-2 flex items-center gap-2 text-sm text-slate-700">
        <span className={`size-2 rounded-full ${active.length || filling || searching ? "animate-pulse bg-sky-500" : on ? "bg-emerald-500" : "bg-slate-300"}`} />
        {now}
      </p>
      {waiting > 0 && <p className="mt-1 text-sm font-medium text-amber-900">{waiting} need you.</p>}
      {applications.length === 0 ? (
        <p className="mt-4 text-sm text-slate-600">No applications yet.</p>
      ) : (
        <ul className="mt-4 divide-y divide-slate-100">
          {applications.map((a) => (
            <li key={a.id}>
              <Link href={`/applications?id=${a.id}`} className="flex items-start justify-between gap-3 rounded-lg px-2 py-3 hover:bg-slate-50">
                <span className="min-w-0">
                  <span className="block truncate font-medium text-slate-900">{a.title}</span>
                  <span className="text-sm text-slate-600">{a.company} · {when(a.updated_at)}</span>
                  {a.status_detail && NEEDS_YOU.has(a.status) && (
                    <span className="mt-0.5 block text-xs text-slate-500">{a.status_detail}</span>
                  )}
                </span>
                <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-medium ${statusStyle(a.status)}`}>
                  {APPLICATION_STATUS[a.status]}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// ---- more settings -------------------------------------------------------------------------

function Instructions({ initial, onSaved }: { initial: string[]; onSaved: (message: string) => void }) {
  const [text, setText] = useState(initial.join("\n"));
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api("/automation/instructions", {
        method: "PUT",
        body: JSON.stringify({ application_instructions: text.split("\n").map((l) => l.trim()).filter(Boolean) }),
      });
      onSaved("Instructions saved.");
    } catch (err) {
      onSaved(err instanceof Error ? err.message : "Couldn’t save the instructions.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-2">
      <label htmlFor="application-instructions" className="block text-sm font-medium text-slate-900">
        Instructions for AI-written answers
      </label>
      <textarea
        id="application-instructions"
        rows={3}
        maxLength={2410}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={"Keep answers under 120 words.\nLead with relevant backend projects."}
        className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
      />
      <p className="text-xs text-slate-500">One per line, up to 10. They guide wording only, never eligibility or sending.</p>
      <button type="submit" className={quietButton} disabled={busy}>Save instructions</button>
    </form>
  );
}

function Limits({ initial, onSaved }: { initial: AutomationSettings; onSaved: (message: string) => void }) {
  const [form, setForm] = useState(initial);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof AutomationSettings>(key: K, value: AutomationSettings[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api("/automation/settings", {
        method: "PUT",
        body: JSON.stringify({
          enabled: form.enabled,
          discovery_interval_minutes: form.discovery_interval_minutes,
          auto_ai_score: form.auto_ai_score,
          ai_daily_limit: form.ai_daily_limit,
          prepare_drafts: form.prepare_drafts,
          drafts_daily_limit: form.drafts_daily_limit,
          submissions_daily_limit: form.submissions_daily_limit,
        }),
      });
      onSaved("Settings saved.");
    } catch (err) {
      onSaved(err instanceof Error ? err.message : "Couldn’t save the settings.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block text-sm text-slate-700">
          Check every (minutes)
          <input type="number" min={10} max={2880} step={5} required className={numberStyle}
            value={form.discovery_interval_minutes} onChange={(e) => set("discovery_interval_minutes", Number(e.target.value))} />
        </label>
        <label className="block text-sm text-slate-700">
          Applications started per day
          <input type="number" min={0} max={25} required className={numberStyle}
            value={form.drafts_daily_limit} onChange={(e) => set("drafts_daily_limit", Number(e.target.value))} />
        </label>
        <label className="block text-sm text-slate-700">
          Applications sent per day
          <input type="number" min={0} max={10} required className={numberStyle}
            value={form.submissions_daily_limit} onChange={(e) => set("submissions_daily_limit", Number(e.target.value))} />
        </label>
      </div>
      <label className="flex flex-wrap items-center gap-2 text-sm text-slate-800">
        <input type="checkbox" checked={form.auto_ai_score} onChange={(e) => set("auto_ai_score", e.target.checked)} />
        Also AI-score matching jobs, up to
        <input type="number" min={0} max={100} aria-label="AI scores per day"
          className="w-16 rounded-md border border-slate-300 px-2 py-0.5 text-sm"
          value={form.ai_daily_limit} onChange={(e) => set("ai_daily_limit", Number(e.target.value))} />
        a day
      </label>
      <button type="submit" className={quietButton} disabled={busy}>{busy ? "Saving…" : "Save limits"}</button>
    </form>
  );
}

function MoreSettings({ status, tasks, onChange }: {
  status: AutomationStatus;
  tasks: TaskRun[];
  onChange: (message: string) => void;
}) {
  const { withReauth, dialog } = useReauth();
  const [busy, setBusy] = useState(false);
  const paused = status.settings.paused;

  async function act(path: string) {
    setBusy(true);
    try {
      const res = await api<{ message?: string } | null>(path, { method: "POST" });
      onChange(res?.message ?? "Done.");
    } catch (err) {
      onChange(err instanceof Error ? err.message : "That didn’t work.");
    } finally {
      setBusy(false);
    }
  }

  async function previewOnly() {
    setBusy(true);
    try {
      await withReauth(() =>
        api("/automation/mode", { method: "PUT", body: JSON.stringify({ mode: "dry_run", acknowledge_autonomous: false }) }),
      );
      window.dispatchEvent(new Event("jobapplier:mode"));
      onChange("Preview only: nothing will be sent.");
    } catch (err) {
      onChange(err instanceof Error ? err.message : "Couldn’t change the mode.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className={`${card} group`}>
      <summary className="flex cursor-pointer list-none items-center justify-between text-sm font-semibold text-slate-900">
        More settings
        <ChevronDown className="size-4 transition group-open:rotate-180" aria-hidden />
      </summary>
      <div className="mt-5 space-y-6">
        <Instructions initial={status.settings.application_instructions ?? []} onSaved={onChange} />
        <Limits key={JSON.stringify(status.settings)} initial={status.settings} onSaved={onChange} />

        <div className="flex flex-wrap gap-2">
          <button type="button" className={quietButton} disabled={busy || paused || !status.settings.enabled}
            onClick={() => void act("/automation/run-now")}>
            Check for jobs now
          </button>
          <button type="button" className={quietButton} disabled={busy}
            onClick={() => void act(paused ? "/automation/resume" : "/automation/pause")}>
            {paused ? "Resume automation" : "Pause everything"}
          </button>
          {status.operating_mode !== "dry_run" && (
            <button type="button" className={quietButton} disabled={busy} onClick={() => void previewOnly()}>
              Switch to preview only
            </button>
          )}
        </div>
        <p className="text-xs text-slate-500">
          Worker {status.worker_online ? "online" : "not running"} · last seen {when(status.worker_last_seen)} ·
          sent today: {status.submissions_today}
          {status.globally_paused && " · paused on the server (AUTOMATION_PAUSED)"}
        </p>

        <div>
          <h3 className="mb-2 text-sm font-semibold text-slate-900">Recent activity log</h3>
          {tasks.length === 0 ? (
            <p className="text-sm text-slate-600">Nothing yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm">
              {tasks.slice(0, 25).map((task) => (
                <li key={task.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                  <span className="font-medium text-slate-900">{KIND_LABEL[task.kind] ?? task.kind}</span>
                  <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATE_STYLE[task.state]}`}>{task.state}</span>
                  <span className="text-slate-500">{when(task.created_at)}</span>
                  <span className="text-slate-700">{summary(task)}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      {dialog}
    </details>
  );
}

// ---- page ----------------------------------------------------------------------------------

export function AutomationWorkspace() {
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [tasks, setTasks] = useState<TaskRun[]>([]);
  const [applications, setApplications] = useState<Application[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const load = useCallback(() => setRefresh((n) => n + 1), []);
  const changed = useCallback((message: string) => {
    setNotice(message);
    load();
  }, [load]);

  useEffect(() => {
    const controller = new AbortController();
    const fetchAll = () =>
      Promise.all([
        api<AutomationStatus>("/automation/status", { signal: controller.signal }),
        api<TaskRun[]>("/automation/tasks?limit=50", { signal: controller.signal }),
        api<Application[]>("/applications?limit=10", { signal: controller.signal }),
      ])
        .then(([s, t, a]) => {
          setStatus(s);
          setTasks(t);
          setApplications(a);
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

  if (!status) {
    return error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : <p role="status">Loading…</p>;
  }

  const on = status.settings.enabled && status.settings.prepare_drafts;
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <AutoApply status={status} tasks={tasks} onChange={changed} />
      {notice && <p role="status" className="px-1 text-sm text-slate-700">{notice}</p>}
      <Activity applications={applications} tasks={tasks} on={on} next={status.settings.next_discovery_at} />
      <MoreSettings status={status} tasks={tasks} onChange={changed} />
    </div>
  );
}
