"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";
import { safeUrl } from "@/lib/jobs";
import {
  APPLICATION_STATUS,
  IN_FLIGHT,
  MAYBE_SENT,
  RECRUITMENT_STATUS,
  type Application,
  type ApplicationDetail,
} from "@/lib/applications";

const PAGE_SIZE = 25;
const linkStyle = "font-medium text-indigo-700 hover:underline";
const buttonStyle = "rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50";
const panelStyle = "space-y-4 rounded-xl border border-slate-200 bg-white p-5";
const dismissStyle = "rounded-lg border border-slate-200 px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-50 disabled:opacity-50";

/** Not for me: delete an unsent application; automation won't prepare that job again. */
async function dismissApplication(id: string, title: string): Promise<boolean> {
  if (!window.confirm(`Remove "${title}"? JobApplier won't apply to this role again.`)) return false;
  await api<void>(`/applications/${id}`, { method: "DELETE" });
  return true;
}

function canDismiss(status: string) {
  return !IN_FLIGHT.includes(status) && !MAYBE_SENT.includes(status);
}

function ApplicationHistory({ id }: { id: string }) {
  const [detail, setDetail] = useState<ApplicationDetail | null>(null);
  const [error, setError] = useState("");
  const [running, setRunning] = useState(false);
  const [mode, setMode] = useState("dry_run");
  const [live, setLive] = useState(false);
  const { withReauth, dialog } = useReauth();
  const router = useRouter();

  async function dismiss() {
    if (!detail) return;
    try {
      if (await dismissApplication(id, detail.title)) router.push("/applications");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t remove it.");
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    api<ApplicationDetail>(`/applications/${id}`, { signal: controller.signal })
      .then(setDetail)
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    api<{ operating_mode: string; employer_submission: boolean }>("/automation/status", { signal: controller.signal })
      .then((s) => {
        setMode(s.operating_mode);
        setLive(s.employer_submission);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [id]);

  const submitting = IN_FLIGHT.includes(detail?.status ?? "");
  const unverified = detail?.status === "submission_unverified";
  const employerUrl = detail?.application_url ? safeUrl(detail.application_url) : null;

  useEffect(() => {
    if (!submitting) return;
    const controller = new AbortController();
    const timer = window.setInterval(() => {
      api<ApplicationDetail>(`/applications/${id}`, { signal: controller.signal })
        .then(setDetail)
        .catch(() => undefined);
    }, 2500);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, [id, submitting]);

  async function submit() {
    const destination = live ? detail?.company ?? "the employer" : "the practice portal";
    if (!window.confirm(`Submit this application to ${destination}?`)) return;
    setRunning(true);
    setError("");
    const requestId = crypto.randomUUID();
    try {
      setDetail(await withReauth(() => api<ApplicationDetail>(`/applications/${id}/submit`, {
        method: "POST",
        body: JSON.stringify({ request_id: requestId, confirm: true, target: live ? "employer" : "practice" }),
      })));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t submit.");
    } finally {
      setRunning(false);
    }
  }

  async function resolve(arrived: boolean) {
    const question = arrived
      ? "Mark this application as submitted? Only do this if the employer has it."
      : "Mark this as not received? You'll need a new preview before applying again.";
    if (!window.confirm(question)) return;
    setRunning(true);
    setError("");
    try {
      setDetail(await api<ApplicationDetail>(`/applications/${id}/resolve`, {
        method: "POST",
        body: JSON.stringify({ arrived }),
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t update the application.");
    } finally {
      setRunning(false);
    }
  }

  async function runPreview() {
    setRunning(true);
    setError("");
    try {
      const result = await api<ApplicationDetail>(`/applications/${id}/dry-run`, {
        method: "POST",
        body: JSON.stringify({ request_id: crypto.randomUUID() }),
      });
      setDetail(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t load the dry run.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-4">
      <Link href="/applications" className={linkStyle}>All applications</Link>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
      {!detail && !error && <p role="status">Loading application…</p>}
      {detail && (
        <section className={panelStyle}>
          <div>
            <h2 className="text-lg font-semibold text-slate-900">{detail.title}</h2>
            <p className="text-sm text-slate-600">{detail.company}</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            {!MAYBE_SENT.includes(detail.status) && !submitting && (
              <button type="button" className={buttonStyle} onClick={runPreview} disabled={running}>
                {running ? "Running…" : live ? "Preview employer form" : "Run practice preview"}
              </button>
            )}
            <p role="status" className="text-sm text-slate-700">{APPLICATION_STATUS[detail.status]}</p>
            {mode !== "dry_run" && detail.status === "preview_ready" &&
              Boolean(detail.live_preview_ready) === live && detail.missing_fields.length === 0 && (
              <button type="button" className={buttonStyle} disabled={running} onClick={submit}>
                {live ? "Submit to employer" : "Submit to practice portal"}
              </button>
            )}
            {canDismiss(detail.status) && !running && (
              <button type="button" className={dismissStyle} onClick={dismiss}>
                Not for me
              </button>
            )}
          </div>
          {detail.status === "submitted" && (
            <p className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
              Submitted {detail.submitted_at ? new Date(detail.submitted_at).toLocaleString() : ""}
              {detail.submitted_by === "automation" ? " by Autonomous mode" : ""}.
              {detail.submission_target === "employer" ? " Employer submission." : " Practice submission."}{" "}
              <span className="font-mono">{detail.confirmation_ref}</span>
              {detail.confirmation_evidence && (
                <span className="mt-1 block">Evidence: {detail.confirmation_evidence}</span>
              )}
            </p>
          )}
          {unverified && (
            <div className="space-y-2 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
              <p>
                JobApplier pressed Submit but never saw the employer confirm it, so it won’t send
                this again on its own. Check your email or the employer’s site, then say what
                happened.
              </p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={buttonStyle} disabled={running} onClick={() => resolve(true)}>
                  The employer has it
                </button>
                <button type="button" className={dismissStyle} disabled={running} onClick={() => resolve(false)}>
                  It didn’t go through
                </button>
                {employerUrl && (
                  <a href={employerUrl} target="_blank" rel="noreferrer" className={linkStyle}>
                    Open employer site
                  </a>
                )}
              </div>
            </div>
          )}
          {dialog}
          {detail.status_detail && <p className="text-sm text-slate-700">{detail.status_detail}</p>}
          {detail.status === "preview_ready" && live && !detail.live_preview_ready && (
            <p className="text-sm text-amber-800">Run an employer preview before submitting.</p>
          )}
          {(detail.status === "needs_action" || detail.status === "manual_only") &&
            employerUrl && (
              <a href={employerUrl} target="_blank" rel="noreferrer" className={linkStyle}>
                Open employer application
              </a>
            )}
          {!!detail.form_summary?.length && (
            <div>
              <h3 className="mb-2 font-medium text-slate-900">Application answers</h3>
              <dl className="divide-y divide-slate-100 text-sm">
                {detail.form_summary.map(({ label, answer }, index) => (
                  <div key={index} className="py-2">
                    <dt className="font-medium text-slate-900">{label}</dt>
                    <dd className="whitespace-pre-wrap text-slate-700">{answer || "Blank"}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
          {detail.recruitment_status && (
            <p className="text-sm text-slate-700">
              From your email: <span className="font-medium">{RECRUITMENT_STATUS[detail.recruitment_status] ?? detail.recruitment_status}</span>{" "}
              <Link href={`/inbox?application=${id}`} className="text-indigo-700 hover:underline">See messages</Link>
            </p>
          )}
          {detail.status === "awaiting_answers" && (
            <p className="text-sm text-amber-800">
              <Link href={`/clarifications?application=${id}`} className="font-medium underline">Answer the application questions</Link>, then run the preview again.
            </p>
          )}
          {detail.status === "preview_failed" && (
            <p className="text-sm text-rose-700">The preview could not finish. Check that Playwright Chromium is installed and retry.</p>
          )}
          {(detail.status === "preview_ready" || detail.status === "needs_review" || detail.status === "submitted") && (
            <>
              {detail.missing_fields.length > 0 && (
                <p className="text-sm text-amber-800">Missing fields — {detail.missing_fields.join(", ")}.</p>
              )}
              {detail.missing_fields.some((f) => /transcript/i.test(f)) && (
                <p className="text-sm text-amber-800">
                  This form asks for a transcript. <Link href="/documents" className="font-medium underline">Upload it in Documents</Link>, then run the preview again.
                </p>
              )}
              {detail.resume_attached && <p className="text-sm text-slate-700">Default résumé attached in preview.</p>}
              <Image
                unoptimized
                src={`/api/applications/${id}/screenshot?v=${encodeURIComponent(detail.updated_at)}`}
                alt="Application form preview"
                width={1280}
                height={720}
                className="h-auto w-full max-w-3xl rounded-lg border border-slate-200"
              />
            </>
          )}
          <div>
            <h3 className="mb-2 font-medium text-slate-900">Activity</h3>
            <ol className="space-y-3 border-l border-slate-200 pl-4 text-sm">
              {detail.events.map((event) => (
                <li key={event.id} className="flex flex-wrap gap-x-3 gap-y-1">
                  <span>{APPLICATION_STATUS[event.status]}</span>
                  <time dateTime={event.created_at} className="text-slate-600">
                    {new Date(event.created_at).toLocaleString()}
                  </time>
                </li>
              ))}
            </ol>
          </div>
        </section>
      )}
    </div>
  );
}

function ApplicationsList() {
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState<Application[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api<Application[]>(`/applications?limit=${PAGE_SIZE + 1}&offset=${offset}`, { signal: controller.signal })
      .then(setItems)
      .catch((err: Error) => {
        if (!controller.signal.aborted) setError(err.message);
      });
    return () => controller.abort();
  }, [offset]);

  async function dismiss(item: Application) {
    try {
      if (await dismissApplication(item.id, item.title)) {
        setItems((current) => current?.filter((other) => other.id !== item.id) ?? null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t remove it.");
    }
  }

  function changePage(nextOffset: number) {
    setItems(null);
    setError("");
    setOffset(nextOffset);
  }

  if (error) return <p role="alert" className="text-sm text-rose-700">{error}</p>;
  if (!items) return <p role="status">Loading applications…</p>;
  if (items.length === 0 && offset === 0) {
    return (
      <div className={panelStyle}>
        <p>No applications yet. Open a job to prepare an application.</p>
        <Link href="/jobs" className={linkStyle}>Browse jobs</Link>
      </div>
    );
  }

  return (
    <div className={panelStyle}>
      <ul className="divide-y divide-slate-100">
        {items.slice(0, PAGE_SIZE).map((item) => (
          <li key={item.id} className="flex items-center gap-2">
            <Link
              href={`/applications?id=${item.id}`}
              className="flex flex-1 flex-wrap items-center justify-between gap-2 rounded-lg px-3 py-3 hover:bg-slate-50"
            >
              <span>
                <span className="block font-medium text-indigo-700">{item.title}</span>
                <span className="text-sm text-slate-600">{item.company}</span>
              </span>
              <span className="text-sm text-slate-700">{APPLICATION_STATUS[item.status]}</span>
            </Link>
            {canDismiss(item.status) && (
              <button
                type="button"
                className={dismissStyle}
                aria-label={`Not for me: ${item.title} at ${item.company}`}
                onClick={() => dismiss(item)}
              >
                Not for me
              </button>
            )}
          </li>
        ))}
      </ul>
      {(offset > 0 || items.length > PAGE_SIZE) && (
        <nav aria-label="Application pages" className="flex gap-3">
          <button type="button" className={buttonStyle} disabled={offset === 0} onClick={() => changePage(offset - PAGE_SIZE)}>Previous</button>
          <button type="button" className={buttonStyle} disabled={items.length <= PAGE_SIZE} onClick={() => changePage(offset + PAGE_SIZE)}>Next</button>
        </nav>
      )}
    </div>
  );
}

export function ApplicationsWorkspace() {
  const id = useSearchParams().get("id");
  if (id && !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) {
    return (
      <div className="space-y-3">
        <p role="alert">Invalid application link.</p>
        <Link href="/applications" className={linkStyle}>All applications</Link>
      </div>
    );
  }
  return id ? <ApplicationHistory key={id} id={id} /> : <ApplicationsList />;
}
