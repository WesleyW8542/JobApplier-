"use client";

import { useCallback, useEffect, useState } from "react";
import { ExternalLink, X } from "lucide-react";
import { api } from "@/lib/api";
import {
  postedLabel,
  safeUrl,
  SOURCE_INFO,
  TYPE_LABELS,
  type EmploymentType,
  type Job,
  type JobDetail,
  type JobPage,
} from "@/lib/jobs";

const PAGE = 25;

type Filters = {
  q: string;
  days: string;
  type: "" | EmploymentType;
  remote: boolean;
  verified: boolean;
  prefs: boolean;
  closed: boolean;
};

const INITIAL: Filters = { q: "", days: "", type: "", remote: false, verified: false, prefs: false, closed: false };

function query(f: Filters, offset: number): string {
  const p = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.days) p.set("days", f.days);
  if (f.type) p.set("employment_type", f.type);
  if (f.remote) p.set("remote", "true");
  if (f.verified) p.set("verified_only", "true");
  if (f.prefs) p.set("matches_preferences", "true");
  if (f.closed) p.set("include_closed", "true");
  return p.toString();
}

export function JobList({ version, onAddSources }: { version: number; onAddSources: () => void }) {
  const [filters, setFilters] = useState<Filters>(INITIAL);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<JobPage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  const load = useCallback(async (f: Filters, off: number) => {
    try {
      setPage(await api<JobPage>(`/jobs?${query(f, off)}`));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t load jobs.");
    }
  }, []);

  useEffect(() => {
    // Debounced so typing in the search box doesn't send a request per keystroke.
    const t = setTimeout(() => load(filters, offset), 250);
    return () => clearTimeout(t);
  }, [filters, offset, version, load]);

  const set = (patch: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setOffset(0);
  };

  const check = (key: "remote" | "verified" | "prefs" | "closed", label: string) => (
    <label className="flex items-center gap-2 text-sm text-slate-700">
      <input
        type="checkbox"
        checked={filters[key]}
        onChange={(e) => set({ [key]: e.target.checked })}
        className="size-4 rounded border-slate-300 text-indigo-600"
      />
      {label}
    </label>
  );

  return (
    <div className="space-y-4">
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            value={filters.q}
            onChange={(e) => set({ q: e.target.value })}
            placeholder="Search title, company or location"
            aria-label="Search jobs"
            maxLength={200}
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <select
            value={filters.days}
            onChange={(e) => set({ days: e.target.value })}
            aria-label="Posted within"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Any posting date</option>
            <option value="1">Past 24 hours</option>
            <option value="3">Past 3 days</option>
            <option value="7">Past week</option>
            <option value="30">Past month</option>
          </select>
          <select
            value={filters.type}
            onChange={(e) => set({ type: e.target.value as Filters["type"] })}
            aria-label="Job type"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Any type</option>
            {(Object.keys(TYPE_LABELS) as EmploymentType[]).map((t) => (
              <option key={t} value={t}>
                {TYPE_LABELS[t]}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap gap-4">
          {check("prefs", "Matches my preferences")}
          {check("remote", "Remote only")}
          {check("verified", "Verified posting date only")}
          {check("closed", "Include closed")}
        </div>
      </div>

      {error && <p className="text-sm text-rose-600">{error}</p>}
      {!page && !error && <p className="text-sm text-slate-500">Loading…</p>}
      {page && page.total === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
          No jobs match.{" "}
          <button type="button" onClick={onAddSources} className="font-medium text-indigo-600 hover:underline">
            Follow more job boards
          </button>{" "}
          or loosen the filters.
        </div>
      )}

      {page && page.total > 0 && (
        <>
          <p className="text-xs text-slate-500">
            {page.total} job{page.total === 1 ? "" : "s"} · showing {offset + 1}–{offset + page.items.length}
          </p>
          <ul className="space-y-2">
            {page.items.map((job) => (
              <JobRow key={job.id} job={job} onOpen={() => setOpenId(job.id)} />
            ))}
          </ul>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE))}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={offset + PAGE >= page.total}
              onClick={() => setOffset(offset + PAGE)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </>
      )}

      {openId && <JobDrawer id={openId} onClose={() => setOpenId(null)} />}
    </div>
  );
}

function Tags({ job }: { job: Job }) {
  const tag = "rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600";
  return (
    <div className="mt-1 flex flex-wrap gap-1.5">
      {job.employment_type && <span className={tag}>{TYPE_LABELS[job.employment_type]}</span>}
      {job.remote && <span className={tag}>Remote</span>}
      {job.salary_text && <span className={tag}>{job.salary_text}</span>}
      {job.status === "closed" && <span className="rounded-full bg-rose-50 px-2 py-0.5 text-xs text-rose-700">No longer listed</span>}
      <span
        className={`rounded-full px-2 py-0.5 text-xs ${
          job.posted_date_confidence === "verified" ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"
        }`}
      >
        {postedLabel(job)}
      </span>
    </div>
  );
}

function ApplyLink({ url }: { url: string }) {
  const href = safeUrl(url);
  if (!href) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className="flex shrink-0 items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50"
    >
      View posting <ExternalLink className="size-3.5" aria-hidden />
    </a>
  );
}

function JobRow({ job, onOpen }: { job: Job; onOpen: () => void }) {
  return (
    <li className="flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3">
      <button type="button" onClick={onOpen} className="min-w-0 flex-1 text-left">
        <p className="truncate text-sm font-medium text-slate-900 hover:text-indigo-700">{job.title}</p>
        <p className="truncate text-sm text-slate-600">
          {job.company}
          {job.location ? ` · ${job.location}` : ""}
        </p>
        <Tags job={job} />
      </button>
      <ApplyLink url={job.application_url} />
    </li>
  );
}

function JobDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const [job, setJob] = useState<JobDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<JobDetail>(`/jobs/${id}`)
      .then(setJob)
      .catch((e) => setError(e instanceof Error ? e.message : "Couldn’t load the job."));
  }, [id]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="Job details"
        onClick={(e) => e.stopPropagation()}
        className="h-full w-full max-w-2xl overflow-y-auto bg-white p-6 shadow-xl"
      >
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold text-slate-900">{job?.title ?? "Loading…"}</h2>
            {job && (
              <p className="text-sm text-slate-600">
                {job.company}
                {job.location ? ` · ${job.location}` : ""}
              </p>
            )}
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100" aria-label="Close">
            <X className="size-5" aria-hidden />
          </button>
        </div>
        {error && <p className="mt-4 text-sm text-rose-600">{error}</p>}
        {job && (
          <div className="mt-4 space-y-4">
            <Tags job={job} />
            <div className="flex flex-wrap items-center gap-3">
              <ApplyLink url={job.application_url} />
              {job.deadline && (
                <span className="text-sm text-slate-600">Apply by {new Date(job.deadline).toLocaleDateString()}</span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              Found on{" "}
              {job.sources.map((s) => `${SOURCE_INFO[s.source].label} (${s.board})${s.active ? "" : " – removed"}`).join(", ")}.
              First seen {new Date(job.first_seen_at).toLocaleDateString()}. Applying is not automated yet.
            </p>
            {/* Plain text from the job board: rendered as text, never as HTML. */}
            <div className="whitespace-pre-wrap border-t border-slate-200 pt-4 text-sm leading-6 text-slate-700">
              {job.description || "The job board didn’t include a description. Open the posting for details."}
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
