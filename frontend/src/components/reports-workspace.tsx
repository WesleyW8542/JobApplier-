"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";

type NotificationSettings = {
  daily_report: boolean;
  report_interval_hours: number | null;
  report_hour: number;
  timezone: string;
  email_delivery: boolean;
  urgent_alerts: boolean;
  next_report_at: string | null;
};

type SettingsStatus = {
  settings: NotificationSettings;
  email_configured: boolean;
  recipient: string;
  unread: number;
};

type ReportSummary = {
  id: string;
  kind: "daily" | "summary" | "urgent";
  subject: string;
  period_start: string;
  period_end: string;
  delivery: "outbox" | "sent" | "failed";
  sent_at: string | null;
  delivery_error: string | null;
  read_at: string | null;
  created_at: string;
};

type ReportBody = { subject: string; body_text: string };

const buttonStyle =
  "rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50";
const DELIVERY_LABEL: Record<ReportSummary["delivery"], string> = {
  outbox: "In app",
  sent: "Emailed",
  failed: "Email failed",
};
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

function zones(): string[] {
  const supported = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf;
  return supported ? supported("timeZone") : ["UTC"];
}

function SettingsForm({ status, onSaved }: { status: SettingsStatus; onSaved: () => void }) {
  const [form, setForm] = useState(status.settings);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const set = <K extends keyof NotificationSettings>(key: K, value: NotificationSettings[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      await api("/reports/settings", {
        method: "PUT",
        body: JSON.stringify({
          daily_report: form.daily_report,
          report_interval_hours: form.report_interval_hours,
          report_hour: form.report_hour,
          timezone: form.timezone,
          email_delivery: form.email_delivery,
          urgent_alerts: form.urgent_alerts,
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
      <h2 className="font-semibold text-slate-900">Delivery</h2>
      <label className="block text-sm font-medium text-slate-900">
        Summary schedule
        <select
          className="mt-1 block rounded-md border border-slate-300 px-2 py-1 text-sm"
          value={!form.daily_report ? "off" : form.report_interval_hours ?? "daily"}
          onChange={(event) => {
            const value = event.target.value;
            setForm((previous) => ({
              ...previous,
              daily_report: value !== "off",
              report_interval_hours: value === "off" || value === "daily" ? null : Number(value),
            }));
          }}
        >
          <option value="off">Off</option>
          <option value="daily">Daily</option>
          {Array.from({ length: 11 }, (_, index) => index + 2).map((hours) => (
            <option key={hours} value={hours}>Every {hours} hours</option>
          ))}
        </select>
      </label>
      {form.daily_report && !form.report_interval_hours && (
        <div className="flex flex-wrap gap-4">
          <label className="block text-sm text-slate-700">
            Hour
            <select
              className="mt-1 block rounded-md border border-slate-300 px-2 py-1 text-sm"
              value={form.report_hour}
              onChange={(e) => set("report_hour", Number(e.target.value))}
            >
              {Array.from({ length: 24 }, (_, h) => (
                <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
              ))}
            </select>
          </label>
          <label className="block text-sm text-slate-700">
            Time zone
            <select
              className="mt-1 block max-w-xs rounded-md border border-slate-300 px-2 py-1 text-sm"
              value={form.timezone}
              onChange={(e) => set("timezone", e.target.value)}
            >
              {Array.from(new Set(["UTC", form.timezone, ...zones()])).map((z) => (
                <option key={z} value={z}>{z}</option>
              ))}
            </select>
          </label>
        </div>
      )}
      <label className="flex items-center gap-2 text-sm text-slate-900">
        <input type="checkbox" checked={form.urgent_alerts} onChange={(e) => set("urgent_alerts", e.target.checked)} />
        Alert me about applications to review, questions, and recruitment updates (at most once an hour)
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-900">
        <input
          type="checkbox"
          checked={form.email_delivery}
          disabled={!status.email_configured}
          onChange={(e) => set("email_delivery", e.target.checked)}
        />
        Also email them to {status.recipient}
      </label>
      {!status.email_configured && (
        <p className="text-xs text-slate-600">
          Email isn’t set up on this server (SMTP settings in <code>.env</code>), so reports appear here only.
        </p>
      )}
      <p className="text-xs text-slate-600">
        Reports contain counts, job titles and companies. They never include passwords, saved logins, your answers or
        question text.
      </p>
      <div className="flex items-center gap-3">
        <button type="submit" className={buttonStyle} disabled={busy}>{busy ? "Saving…" : "Save"}</button>
        {message && <p role="status" className="text-sm text-slate-700">{message}</p>}
      </div>
      {status.settings.daily_report && (
        <p className="text-xs text-slate-600">Next report {when(status.settings.next_report_at)}.</p>
      )}
    </form>
  );
}

export function ReportsWorkspace() {
  const [status, setStatus] = useState<SettingsStatus | null>(null);
  const [items, setItems] = useState<ReportSummary[]>([]);
  const [open, setOpen] = useState<ReportBody | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<SettingsStatus>("/reports/settings", { signal: controller.signal }),
      api<ReportSummary[]>("/reports", { signal: controller.signal }),
    ])
      .then(([s, r]) => {
        setStatus(s);
        setItems(r);
      })
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    const timer = window.setTimeout(reload, 30_000);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [refresh, reload]);

  async function show(id: string | null) {
    setError("");
    try {
      setOpen(id
        ? await api<ReportBody>(`/reports/${id}`)
        : await api<ReportBody>("/reports/preview", { method: "POST" }));
      if (id) reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t open the report.");
    }
  }

  if (!status) {
    return error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : <p role="status">Loading reports…</p>;
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[22rem_1fr]">
      <div className="space-y-6">
        <SettingsForm key={JSON.stringify(status.settings)} status={status} onSaved={reload} />
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-semibold text-slate-900">History</h2>
            <button type="button" className={buttonStyle} onClick={() => show(null)}>Preview summary</button>
          </div>
          {items.length === 0 ? (
            <p className="text-sm text-slate-700">No reports yet. They appear here once the worker builds them.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {items.map((r) => (
                <li key={r.id}>
                  <button type="button" onClick={() => show(r.id)} className="w-full py-2 text-left hover:bg-slate-50">
                    <span className={`block text-sm ${r.read_at ? "text-slate-700" : "font-semibold text-slate-900"}`}>
                      {r.subject}
                    </span>
                    <span className="text-xs text-slate-500">
                      {when(r.created_at)} · {r.kind === "urgent" ? "Alert" : "Summary"} · {DELIVERY_LABEL[r.delivery]}
                    </span>
                    {r.delivery_error && <span className="block text-xs text-rose-700">{r.delivery_error}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      <section aria-live="polite" className="rounded-xl border border-slate-200 bg-white p-5">
        {error && <p role="alert" className="mb-3 text-sm text-rose-700">{error}</p>}
        {open ? (
          <>
            <h2 className="mb-3 font-semibold text-slate-900">{open.subject}</h2>
            <pre className="whitespace-pre-wrap break-words font-mono text-sm text-slate-800">{open.body_text}</pre>
          </>
        ) : (
          <p className="text-sm text-slate-700">Pick a report or preview a summary.</p>
        )}
      </section>
    </div>
  );
}
