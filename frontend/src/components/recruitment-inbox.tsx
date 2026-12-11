"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ExternalLink } from "lucide-react";
import { api } from "@/lib/api";
import type { Application } from "@/lib/applications";

type Category = "application_received" | "assessment" | "interview" | "offer" | "rejection" | "action_required";

type Mailbox = {
  provider: "gmail" | "outlook";
  mailbox: string;
  status: string;
  tracking_enabled: boolean;
  last_synced_at: string | null;
  last_sync_error: string | null;
};

type Message = {
  id: string;
  sender: string;
  subject: string;
  snippet: string;
  received_at: string;
  category: Category;
  company: string | null;
  application_id: string | null;
  deadlines: { date: string; context: string }[];
  suspicious: boolean;
  flags: string[];
  web_link: string | null;
  status_applied: string | null;
  reviewed: boolean;
};

type Deadline = { message_id: string; company: string | null; category: Category; date: string; context: string };

const CATEGORY: Record<Category, { label: string; style: string }> = {
  offer: { label: "Offer", style: "bg-emerald-100 text-emerald-800" },
  interview: { label: "Interview", style: "bg-sky-100 text-sky-800" },
  assessment: { label: "Assessment", style: "bg-violet-100 text-violet-800" },
  action_required: { label: "Action required", style: "bg-amber-100 text-amber-900" },
  application_received: { label: "Confirmation", style: "bg-slate-100 text-slate-700" },
  rejection: { label: "Not moving forward", style: "bg-rose-100 text-rose-800" },
};
const FLAG_LABEL: Record<string, string> = {
  payment_request: "asks for money or purchases",
  sensitive_data_request: "asks for sensitive personal data",
  credential_request: "asks for a password",
  chat_app_interview: "moves the conversation to a chat app",
  personal_email_sender: "sent from a personal email address",
};
const PROVIDER = { gmail: "Gmail", outlook: "Outlook" };
const buttonStyle =
  "rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50";
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "never");

function MessageCard({
  message,
  applications,
  onChange,
}: {
  message: Message;
  applications: Application[];
  onChange: (m: Message) => void;
}) {
  const [error, setError] = useState("");

  async function patch(body: Record<string, unknown>) {
    setError("");
    try {
      onChange(await api<Message>(`/recruitment/messages/${message.id}`, { method: "PATCH", body: JSON.stringify(body) }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t update the message.");
    }
  }

  const category = CATEGORY[message.category];
  return (
    <article className={`space-y-2 rounded-xl border bg-white p-4 ${message.suspicious ? "border-rose-300" : "border-slate-200"} ${message.reviewed ? "opacity-75" : ""}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${category.style}`}>{category.label}</span>
        <span className="text-sm font-medium text-slate-900">{message.company ?? message.sender}</span>
        <span className="text-xs text-slate-500">{new Date(message.received_at).toLocaleString()}</span>
      </div>
      <h3 className="break-words text-sm font-semibold text-slate-900">{message.subject}</h3>
      {message.snippet && <p className="break-words text-sm text-slate-700">{message.snippet}</p>}
      <p className="text-xs text-slate-500">From {message.sender}</p>
      {message.suspicious && (
        <p role="alert" className="flex gap-2 rounded-lg bg-rose-50 p-2 text-sm text-rose-800">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden />
          Possible scam: this message {message.flags.map((f) => FLAG_LABEL[f] ?? f).join(", ")}. Real employers
          don’t ask for payments, gift cards or bank details. It hasn’t changed any application.
        </p>
      )}
      {message.deadlines.length > 0 && (
        <ul className="space-y-1 text-sm text-amber-900">
          {message.deadlines.map((d) => (
            <li key={d.date}>
              <span className="font-medium">Due {new Date(`${d.date}T00:00:00`).toLocaleDateString()}</span> — {d.context}
            </li>
          ))}
        </ul>
      )}
      {message.status_applied && (
        <p className="text-xs text-slate-600">Updated the application to “{message.status_applied}”.</p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm text-slate-700">
          <span className="sr-only">Category</span>
          <select
            className="rounded-md border border-slate-300 px-2 py-1 text-sm"
            value={message.category}
            onChange={(e) => patch({ category: e.target.value })}
          >
            {Object.entries(CATEGORY).map(([value, { label }]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label className="text-sm text-slate-700">
          <span className="sr-only">Linked application</span>
          <select
            className="max-w-xs rounded-md border border-slate-300 px-2 py-1 text-sm"
            value={message.application_id ?? ""}
            onChange={(e) => patch({ application_id: e.target.value || null })}
          >
            <option value="">Not linked to an application</option>
            {applications.map((a) => (
              <option key={a.id} value={a.id}>{a.company} — {a.title}</option>
            ))}
          </select>
        </label>
        <button type="button" className={buttonStyle} onClick={() => patch({ reviewed: !message.reviewed })}>
          {message.reviewed ? "Mark unreviewed" : "Mark reviewed"}
        </button>
        {message.web_link && (
          <a href={message.web_link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm font-medium text-indigo-700 hover:underline">
            Open in mailbox <ExternalLink className="size-3.5" aria-hidden />
          </a>
        )}
        {message.application_id && (
          <Link href={`/applications?id=${message.application_id}`} className="text-sm font-medium text-indigo-700 hover:underline">
            Application
          </Link>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </article>
  );
}

export function RecruitmentInbox() {
  const application = useSearchParams().get("application");
  const [mailboxes, setMailboxes] = useState<Mailbox[] | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [deadlines, setDeadlines] = useState<Deadline[]>([]);
  const [applications, setApplications] = useState<Application[]>([]);
  const [unreviewedOnly, setUnreviewedOnly] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const reload = useCallback(() => setRefresh((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ unreviewed_only: String(unreviewedOnly) });
    if (application) query.set("application_id", application);
    const signal = controller.signal;
    Promise.all([
      api<{ mailboxes: Mailbox[] }>("/recruitment/status", { signal }),
      api<Message[]>(`/recruitment/messages?${query}`, { signal }),
      api<Deadline[]>("/recruitment/deadlines", { signal }),
      api<Application[]>("/applications", { signal }),
    ])
      .then(([s, m, d, a]) => {
        setMailboxes(s.mailboxes);
        setMessages(m);
        setDeadlines(d);
        setApplications(a);
      })
      .catch((err: Error) => {
        if (!signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [application, unreviewedOnly, refresh]);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      setNotice(await action());
      reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : "That didn’t work.");
    } finally {
      setBusy(false);
    }
  }

  const sync = () =>
    run(async () => {
      const r = await api<{ stored: number; status_updates: number; errors: string[] }>("/recruitment/sync", { method: "POST" });
      const base = `Found ${r.stored} new recruitment message${r.stored === 1 ? "" : "s"}, ${r.status_updates} application update${r.status_updates === 1 ? "" : "s"}.`;
      return r.errors.length ? `${base} ${r.errors.join(" ")}` : base;
    });

  const track = (provider: Mailbox["provider"], enabled: boolean) =>
    run(async () => {
      await api(`/recruitment/tracking/${provider}`, { method: "PUT", body: JSON.stringify({ enabled }) });
      return enabled ? "Tracking on. Messages are checked hourly while the worker runs." : "Tracking off.";
    });

  const clear = () =>
    run(async () => {
      if (!window.confirm("Forget all stored message summaries? Your mailbox isn’t changed.")) return "";
      const r = await api<{ deleted: number }>("/recruitment/messages", { method: "DELETE" });
      return `Removed ${r.deleted} message summaries.`;
    });

  if (!mailboxes) {
    return error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : <p role="status">Loading inbox…</p>;
  }

  const tracking = mailboxes.some((m) => m.tracking_enabled);
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-4">
          <button type="button" className={buttonStyle} disabled={busy || !tracking} onClick={sync}>
            {busy ? "Checking…" : "Check now"}
          </button>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input type="checkbox" checked={unreviewedOnly} onChange={(e) => setUnreviewedOnly(e.target.checked)} />
            Unreviewed only
          </label>
          {application && <Link href="/inbox" className="text-sm font-medium text-indigo-700 hover:underline">All messages</Link>}
        </div>
        {notice && <p role="status" className="text-sm text-slate-700">{notice}</p>}
        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {messages.length === 0 ? (
          <p className="rounded-xl border border-slate-200 bg-white p-5 text-sm text-slate-700">
            {tracking ? "No recruitment messages yet." : "Turn on tracking for a connected mailbox to fill this inbox."}
          </p>
        ) : (
          messages.map((m) => (
            <MessageCard
              key={m.id}
              message={m}
              applications={applications}
              onChange={(updated) => {
                setMessages((all) => all.map((x) => (x.id === updated.id ? updated : x)));
                if (updated.application_id) reload();
              }}
            />
          ))
        )}
      </div>

      <aside className="space-y-6">
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="mb-2 font-semibold text-slate-900">Upcoming deadlines</h2>
          {deadlines.length === 0 ? (
            <p className="text-sm text-slate-700">None in the next two weeks.</p>
          ) : (
            <ul className="space-y-2 text-sm">
              {deadlines.map((d) => (
                <li key={`${d.message_id}-${d.date}`}>
                  <span className="font-medium text-slate-900">{new Date(`${d.date}T00:00:00`).toLocaleDateString()}</span>{" "}
                  <span className="text-slate-700">{CATEGORY[d.category].label} · {d.company ?? "Unknown company"}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-4">
          <h2 className="mb-2 font-semibold text-slate-900">Mailboxes</h2>
          {mailboxes.length === 0 ? (
            <p className="text-sm text-slate-700">
              No mailbox connected. <Link href="/email" className="font-medium text-indigo-700 hover:underline">Connect one</Link>.
            </p>
          ) : (
            <ul className="space-y-3">
              {mailboxes.map((m) => (
                <li key={m.provider} className="space-y-1 text-sm">
                  <label className="flex items-center gap-2 font-medium text-slate-900">
                    <input type="checkbox" checked={m.tracking_enabled} disabled={busy} onChange={(e) => track(m.provider, e.target.checked)} />
                    Track {PROVIDER[m.provider]} ({m.mailbox})
                  </label>
                  <p className="text-xs text-slate-600">Last checked {when(m.last_synced_at)}</p>
                  {m.status === "reconnect" && <p className="text-xs text-amber-800">Reconnect this mailbox on Email Connections.</p>}
                  {m.last_sync_error && <p className="text-xs text-rose-700">{m.last_sync_error}</p>}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-xs text-slate-600">
            Only recent mail with recruitment keywords is read, with read-only access. Bodies are never stored or sent to
            AI; the inbox keeps a short summary.
          </p>
          <button type="button" className={`${buttonStyle} mt-3`} disabled={busy || messages.length === 0} onClick={clear}>
            Forget stored messages
          </button>
        </section>
      </aside>
    </div>
  );
}
