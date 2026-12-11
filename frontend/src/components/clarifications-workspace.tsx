"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { CLARIFICATION_REASON, type Clarification } from "@/lib/clarifications";

const PAGE_SIZE = 25;
const linkStyle = "text-sm font-medium text-indigo-700 hover:underline";
const buttonStyle = "rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50";

function ClarificationCard({
  item,
  onChange,
}: {
  item: Clarification;
  onChange: (item: Clarification) => void;
}) {
  const [answer, setAnswer] = useState(item.suggestion ?? "");
  const [companySpecific, setCompanySpecific] = useState(true);
  const [busy, setBusy] = useState<"suggest" | "approve" | "skip" | null>(null);
  const [error, setError] = useState("");

  async function act(action: "suggest" | "approve" | "skip") {
    setBusy(action);
    setError("");
    try {
      const updated = await api<Clarification>(`/clarifications/${item.id}/${action}`, {
        method: "POST",
        body: action === "approve" ? JSON.stringify({
          answer,
          company_specific: companySpecific,
        }) : undefined,
      });
      if (action === "suggest" && updated.suggestion) setAnswer(updated.suggestion);
      onChange(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t update the clarification.");
    } finally {
      setBusy(null);
    }
  }

  function approve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act("approve");
  }

  return (
    <article className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
      <div>
        <p className="mb-1 text-sm text-slate-600">{item.company} · {item.title}</p>
        <h2 className="whitespace-pre-wrap break-words font-semibold text-slate-900">{item.question}</h2>
      </div>
      {item.status === "pending" ? (
        <>
          <p role="status" className="text-sm text-slate-700">{CLARIFICATION_REASON[item.reason]}</p>
          {item.reason === "provider_setup" && <Link href="/providers" className={linkStyle}>AI Providers</Link>}
          {!item.sensitive && (
            <div className="flex flex-wrap items-center gap-3">
              <button type="button" className={buttonStyle} disabled={busy !== null} onClick={() => act("suggest")}>
                {busy === "suggest" ? "Drafting…" : "Draft from notes"}
              </button>
              <p className="text-xs text-slate-600">Sends relevant excerpts and this question to your configured AI provider.</p>
            </div>
          )}
          {item.citations.length > 0 && (
            <ul aria-label="Source passages" className="space-y-2 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
              {item.citations.map((source) => (
                <li key={JSON.stringify(source)}>
                  <span className="font-medium">{source.label}</span>
                  <blockquote className="whitespace-pre-wrap break-words">{source.quote}</blockquote>
                </li>
              ))}
            </ul>
          )}
          {item.reason === "credential" ? (
            <button type="button" className={buttonStyle} disabled={busy !== null} onClick={() => act("skip")}>
              {busy === "skip" ? "Skipping…" : "Skip question"}
            </button>
          ) : (
            <form onSubmit={approve} className="space-y-3">
              <label className="block text-sm font-medium text-slate-900">
                Your answer
                <textarea
                  required
                  maxLength={10000}
                  rows={4}
                  value={answer}
                  disabled={busy !== null}
                  onChange={(event) => setAnswer(event.target.value)}
                  className="mt-1 block w-full rounded-lg border border-slate-300 p-2 font-normal"
                />
              </label>
              {!item.sensitive && (
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input
                    type="checkbox"
                    checked={companySpecific}
                    onChange={(event) => setCompanySpecific(event.target.checked)}
                  />
                  Save for this company only
                </label>
              )}
              <div className="flex flex-wrap gap-2">
                <button type="submit" className={buttonStyle} disabled={busy !== null || !answer.trim()}>
                  {busy === "approve" ? "Approving…" : "Approve answer"}
                </button>
                <button type="button" className={buttonStyle} disabled={busy !== null} onClick={() => act("skip")}>
                  {busy === "skip" ? "Skipping…" : "Skip question"}
                </button>
              </div>
            </form>
          )}
        </>
      ) : (
        <div className="space-y-2 text-sm text-slate-700">
          <p role="status">
            {item.status === "skipped" ? "Skipped." : item.answer_id ? "Approved and saved to your answer library." : "Approved for this application."}
          </p>
          {item.approved_answer && <p className="whitespace-pre-wrap break-words">{item.approved_answer}</p>}
        </div>
      )}
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      <Link href={`/applications?id=${item.application_id}`} className={linkStyle}>
        {item.status === "pending" ? "Open application" : "Return to application"}
      </Link>
    </article>
  );
}

function Inbox({ application }: { application: string | null }) {
  const [items, setItems] = useState<Clarification[] | null>(null);
  const [error, setError] = useState("");
  const [pendingOnly, setPendingOnly] = useState(!application);
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [resolved, setResolved] = useState<Clarification | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({
      limit: String(PAGE_SIZE + 1),
      offset: String(offset),
      pending_only: String(pendingOnly),
    });
    if (application) query.set("application_id", application);
    api<Clarification[]>(`/clarifications?${query}`, { signal: controller.signal })
      .then(setItems)
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [application, pendingOnly, offset, refresh]);

  function move(nextOffset: number) {
    setItems(null);
    setError("");
    setOffset(nextOffset);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={pendingOnly} onChange={(event) => {
            setResolved(null);
            setPendingOnly(event.target.checked);
            move(0);
          }} />
          Pending only
        </label>
        {application && <Link href="/clarifications" className={linkStyle}>All clarifications</Link>}
        <Link href={application ? `/applications?id=${application}` : "/applications"} className={linkStyle}>
          {application ? "Return to application" : "Applications"}
        </Link>
      </div>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      {!items && !error && <p role="status">Loading clarifications…</p>}
      {resolved && (
        <div role="status" className="flex flex-wrap gap-2 rounded-lg bg-slate-50 p-3 text-sm text-slate-700">
          <span>{resolved.status === "skipped" ? "Question skipped." : "Answer approved."}</span>
          <Link href={`/applications?id=${resolved.application_id}`} className={linkStyle}>Return to application</Link>
        </div>
      )}
      {items?.length === 0 && <p className="text-sm text-slate-700">{pendingOnly ? "No pending questions." : "No questions yet."}</p>}
      {items?.slice(0, PAGE_SIZE).map((item) => (
        <ClarificationCard
          key={item.id}
          item={item}
          onChange={(updated) => {
            if (pendingOnly && updated.status !== "pending") {
              setResolved(updated);
              move(0);
              setRefresh((value) => value + 1);
            } else {
              setItems((current) =>
                current?.map((existing) => existing.id === updated.id ? updated : existing) ?? null);
            }
          }}
        />
      ))}
      {(offset > 0 || (items?.length ?? 0) > PAGE_SIZE) && (
        <nav aria-label="Clarification pages" className="flex gap-2">
          <button type="button" className={buttonStyle} disabled={offset === 0} onClick={() => move(offset - PAGE_SIZE)}>Previous</button>
          <button type="button" className={buttonStyle} disabled={(items?.length ?? 0) <= PAGE_SIZE} onClick={() => move(offset + PAGE_SIZE)}>Next</button>
        </nav>
      )}
    </div>
  );
}

export function ClarificationsWorkspace() {
  const application = useSearchParams().get("application");
  if (application && !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(application)) {
    return <Link href="/clarifications" className={linkStyle}>All clarifications</Link>;
  }
  return <Inbox key={application} application={application} />;
}
