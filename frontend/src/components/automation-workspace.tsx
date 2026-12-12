"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { Pause, Play } from "lucide-react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";
import { APPLICATION_STATUS, type Application } from "@/lib/applications";

type AutomationSettings = {
  enabled: boolean;
  discovery_interval_hours: number;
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

type Mode = "dry_run" | "review" | "autonomous";
const MODES: { value: Mode; label: string; text: string }[] = [
  { value: "dry_run", label: "Dry run", text: "Prepare and preview applications. Nothing is ever submitted." },
  { value: "review", label: "Review", text: "You press Submit on each reviewed preview." },
  { value: "autonomous", label: "Autonomous", text: "Eligible drafts with a clean preview are submitted for you, within the daily limit." },
];
const RANK: Record<Mode, number> = { dry_run: 0, review: 1, autonomous: 2 };

function ModeSection({ status, onSaved }: { status: AutomationStatus; onSaved: () => void }) {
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
      window.dispatchEvent(new Event("jobapplier:mode"));
      onSaved();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Couldn’t change the mode.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <form id="operating-mode" onSubmit={save} className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="font-semibold text-slate-900">Operating mode</h2>
        <fieldset className="space-y-2" disabled={busy}>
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
            {status.employer_submission
              ? "I authorize JobApplier to send eligible applications to employers without asking me each time."
              : "I authorize automatic submissions to the practice portal."}
            {" "}My daily submission limit still applies.
          </label>
        )}
        <p className="text-xs text-slate-600">
          {status.employer_submission ? "Live employer submissions are enabled." : "Submissions use the practice portal."}
          {" "}Changing the mode asks for your password.
          {status.submissions_today > 0 && ` Submitted today: ${status.submissions_today}.`}
        </p>
        <div className="flex items-center gap-3">
          <button type="submit" className={buttonStyle} disabled={busy || (choice === "autonomous" && !ack)}>
            {busy ? "Saving…" : "Save mode"}
          </button>
          {message && <p role="status" className="text-sm text-slate-700">{message}</p>}
        </div>
      </form>
      {dialog}
    </section>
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
  submit_application: "Submit application",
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

function SettingsForm({ initial, mode, onSaved }: {
  initial: AutomationSettings;
  mode: Mode;
  onSaved: () => void;
}) {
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
        <input
          type="checkbox"
          checked={form.enabled}
          onChange={(event) => {
            const enabled = event.target.checked;
            setForm((previous) => ({
              ...previous,
              enabled,
              prepare_drafts: previous.prepare_drafts || (enabled && mode !== "dry_run"),
            }));
          }}
        />
        Run automation in the background
      </label>
      <p className="text-xs text-slate-600">
        Saving with automation on starts discovery on the worker&apos;s next check.
      </p>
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
          Drafts use eligible postings with a verified date in the last 24 hours.
          Review mode waits for your approval. Autonomous mode submits complete applications within your limit.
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

function StartApplying({ status, onStarted }: { status: AutomationStatus; onStarted: () => void }) {
  const [instructions, setInstructions] = useState(
    () => (status.settings.application_instructions ?? []).join("\n"),
  );
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const blocked = status.settings.paused || status.globally_paused || status.operating_mode === "dry_run";

  async function save(start: boolean) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const body = JSON.stringify({
        application_instructions: instructions.split("\n").map((line) => line.trim()).filter(Boolean),
      });
      if (start) {
        const result = await api<{ message: string }>("/automation/start", { method: "POST", body });
        setNotice(result.message);
        onStarted();
      } else {
        await api("/automation/instructions", { method: "PUT", body });
        setNotice("Instructions saved.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save your application instructions.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={(event) => { event.preventDefault(); void save(true); }}
      className="space-y-4 rounded-xl border border-indigo-200 bg-white p-5"
    >
      <div>
        <h2 className="font-semibold text-slate-900">Start applying</h2>
        <p className="mt-1 text-sm text-slate-600">
          Start discovery and draft preparation using your followed sources, job preferences, and daily limits.
        </p>
      </div>
      <div className="space-y-1.5">
        <label htmlFor="application-instructions" className="block text-sm font-medium text-slate-900">
          Instructions for AI answers
        </label>
        <textarea
          id="application-instructions"
          aria-describedby="application-instructions-help"
          rows={4}
          maxLength={2410}
          value={instructions}
          onChange={(event) => setInstructions(event.target.value)}
          placeholder={"Keep answers under 120 words.\nLead with relevant backend projects."}
          className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm text-slate-900"
        />
        <p id="application-instructions-help" className="text-xs text-slate-600">
          Optional. Enter up to 10 instructions, one per line, with up to 240 characters each.
          Use Jobs preferences to set which roles to pursue.
        </p>
      </div>
      {status.operating_mode === "dry_run" && (
        <p className="text-sm text-slate-700">
          Save Review or Autonomous in <a href="#operating-mode" className="font-medium underline">Operating mode</a> to start applying.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={busy || blocked}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          Start applying
        </button>
        <button type="button" disabled={busy} onClick={() => void save(false)} className={buttonStyle}>
          Save instructions
        </button>
      </div>
      {notice && <p role="status" className="text-sm text-slate-700">{notice}</p>}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </form>
  );
}


const IN_PROGRESS = new Set<Application["status"]>(["draft", "ready_to_resume", "submitting"]);
const NEEDS_YOU = new Set<Application["status"]>([
  "preview_ready", "needs_review", "awaiting_answers", "needs_action", "manual_only", "preview_failed", "submit_failed",
]);

function statusStyle(status: Application["status"]): string {
  if (status === "submitted") return "bg-emerald-100 text-emerald-800";
  if (IN_PROGRESS.has(status)) return "bg-sky-100 text-sky-800";
  if (status === "preview_failed" || status === "submit_failed") return "bg-rose-100 text-rose-800";
  if (NEEDS_YOU.has(status)) return "bg-amber-100 text-amber-900";
  return "bg-slate-100 text-slate-700";
}

/** What the worker is doing right now, and where each recent application stands. */
function ApplicationActivity({ applications, tasks }: { applications: Application[]; tasks: TaskRun[] }) {
  const running = tasks.filter((t) => t.state === "running");
  const active = applications.filter((a) => IN_PROGRESS.has(a.status));
  const searching = running.some((t) => t.kind === "discover" || t.kind === "match");
  const filling = running.some((t) => t.kind === "prepare_draft");
  const queued = tasks.filter((t) => t.state === "queued" && (t.kind === "prepare_draft" || t.kind === "submit_application")).length;
  const waiting = applications.filter((a) => NEEDS_YOU.has(a.status)).length;

  return (
    <section aria-labelledby="activity-title" className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
      <div>
        <h2 id="activity-title" className="font-semibold text-slate-900">Application activity</h2>
        <p className="text-xs text-slate-600">Updates every 10 seconds.</p>
      </div>
      <div role="status" className="space-y-1 rounded-lg bg-slate-50 p-3 text-sm text-slate-800">
        {active.map((a) => (
          <p key={a.id}>
            <span className="font-medium">{a.status === "submitting" ? "Sending" : "Filling the form for"}</span>{" "}
            {a.title} at {a.company}
            {a.status === "submitting" ? "…" : a.status === "ready_to_resume" ? " (resuming with your answers)…" : "…"}
          </p>
        ))}
        {active.length === 0 && filling && <p><span className="font-medium">Opening an employer form…</span></p>}
        {searching && <p><span className="font-medium">Looking for new jobs</span> posted in the last 24 hours…</p>}
        {active.length === 0 && !filling && !searching && <p>Idle. Nothing is being filled or sent right now.</p>}
        {queued > 0 && <p className="text-slate-600">{queued} application step(s) waiting in line.</p>}
        {waiting > 0 && <p className="text-amber-900">{waiting} application(s) need you. Open one below.</p>}
      </div>
      {applications.length === 0 ? (
        <p className="text-sm text-slate-700">No applications yet. Press Start applying to begin.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {applications.map((a) => (
            <li key={a.id}>
              <Link href={`/applications?id=${a.id}`} className="flex flex-wrap items-start justify-between gap-2 rounded-lg px-2 py-2.5 hover:bg-slate-50">
                <span className="min-w-0">
                  <span className="block font-medium text-indigo-700">{a.title}</span>
                  <span className="text-sm text-slate-600">{a.company} · {when(a.updated_at)}</span>
                  {a.status_detail && <span className="block text-xs text-slate-600">{a.status_detail}</span>}
                </span>
                <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusStyle(a.status)}`}>
                  {APPLICATION_STATUS[a.status]}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      <Link href="/applications" className="text-sm font-medium text-indigo-700 hover:underline">All applications</Link>
    </section>
  );
}

export function AutomationWorkspace() {
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [tasks, setTasks] = useState<TaskRun[]>([]);
  const [applications, setApplications] = useState<Application[]>([]);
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

      <StartApplying status={status} onStarted={load} />

      <ApplicationActivity applications={applications} tasks={tasks} />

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
          <p className="text-xs text-slate-600">{status.employer_submission ? "Real employer forms" : "Practice forms"}</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs uppercase tracking-wide text-slate-500">Next discovery</p>
          <p className="font-semibold text-slate-900">
            {status.settings.enabled ? when(status.settings.next_discovery_at) : "Off"}
          </p>
          <button type="button" className={`${buttonStyle} mt-2`} disabled={busy || paused || !status.settings.enabled} onClick={() => act("/automation/run-now")}>
            Run automation now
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

      <ModeSection
        key={`mode-${status.settings.operating_mode}`}
        status={status}
        onSaved={() => {
          setNotice("Mode saved.");
          void load();
        }}
      />

      <SettingsForm key={JSON.stringify(status.settings)} initial={status.settings} mode={status.operating_mode} onSaved={load} />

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
