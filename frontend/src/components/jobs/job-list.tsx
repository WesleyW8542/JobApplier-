"use client";

import { useCallback, useEffect, useState } from "react";
import { Bookmark, BookmarkCheck, EyeOff, ExternalLink, Sparkles, Undo2, X } from "lucide-react";
import { aiErrorMessage, MatchPanel } from "@/components/jobs/match-panel";
import { api } from "@/lib/api";
import {
  ELIGIBILITY_LABELS,
  postedLabel,
  scoreTone,
  safeUrl,
  SOURCE_INFO,
  TYPE_LABELS,
  type EmploymentType,
  type InternshipTrack,
  type Job,
  type JobDetail,
  type JobPage,
  type MatchSummary,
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
  recommended: boolean;
  saved: boolean;
  sort: "recent" | "score";
};

const INITIAL: Filters = {
  q: "",
  days: "1",
  type: "",
  remote: false,
  verified: true,
  prefs: false,
  closed: false,
  recommended: false,
  saved: false,
  sort: "recent",
};

function query(f: Filters, offset: number, track: InternshipTrack | ""): string {
  const p = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.days === "discovered") p.set("first_seen_days", "1");
  else if (f.days) p.set("days", f.days);
  if (track) p.set("internship_track", track);
  else if (f.type) p.set("employment_type", f.type);
  if (f.remote) p.set("remote", "true");
  if (f.verified && f.days !== "discovered") p.set("verified_only", "true");
  if (f.prefs) p.set("matches_preferences", "true");
  if (f.closed) p.set("include_closed", "true");
  if (f.recommended) p.set("recommended", "true");
  if (f.saved) p.set("saved_only", "true");
  p.set("sort", f.sort);
  return p.toString();
}

export function JobList({ active, track, version, onAddSources }: {
  track: InternshipTrack | "";
  active: boolean;
  version: number;
  onAddSources: () => void;
}) {
  const [filters, setFilters] = useState<Filters>(() => ({ ...INITIAL, days: track ? "discovered" : INITIAL.days }));
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<JobPage | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  // Bumped after match scores are refreshed, and after any change that affects the list.
  const [refreshed, setRefreshed] = useState(0);
  const [bulk, setBulk] = useState<string | null>(null);
  const reload = () => setRefreshed((n) => n + 1);

  useEffect(() => {
    // Recompute rule scores for anything new or changed (cheap when nothing changed).
    api("/matches/refresh", { method: "POST" })
      .catch(() => undefined)
      .finally(() => setRefreshed((n) => n + 1));
  }, [version]);

  const load = useCallback(async (f: Filters, off: number, signal: AbortSignal) => {
    try {
      const result = await api<JobPage>(`/jobs?${query(f, off, track)}`, { signal });
      if (!signal.aborted) {
        setPage(result);
        setLastUpdated(new Date());
        setError(null);
      }
    } catch (e) {
      if (!signal.aborted) setError(e instanceof Error ? e.message : "Couldn’t load jobs.");
    }
  }, [track]);

  useEffect(() => {
    if (!active || refreshed === 0) return;
    const controller = new AbortController();
    let loading = false;
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      if (loading || controller.signal.aborted) return;
      clearTimeout(timer);
      loading = true;
      if (!document.hidden) await load(filters, offset, controller.signal);
      loading = false;
      if (!controller.signal.aborted) timer = setTimeout(refresh, 30_000);
    }
    const onVisible = () => {
      if (!document.hidden) void refresh();
    };
    timer = setTimeout(refresh, 250);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [active, filters, offset, refreshed, load]);

  async function setState(job: Job, state: MatchSummary["state"]) {
    await api(`/matches/${job.id}/state`, { method: "PUT", body: JSON.stringify({ state }) }).catch((e) =>
      setError(e instanceof Error ? e.message : "Couldn’t update the job."),
    );
    reload();
  }

  async function scorePageWithAI() {
    const todo = (page?.items ?? []).filter((j) => j.match && (j.match.ai_score === null || j.match.ai_stale));
    if (todo.length === 0) {
      setBulk("Every job on this page already has an up-to-date AI score.");
      return;
    }
    for (const [i, job] of todo.entries()) {
      setBulk(`Scoring ${i + 1} of ${todo.length} with AI…`);
      try {
        await api(`/matches/${job.id}/ai-score`, { method: "POST" });
      } catch (e) {
        // Pause on the first failure: the reason (no provider, limit reached) applies to the rest.
        setBulk(`Stopped after ${i} of ${todo.length}. ${aiErrorMessage(e).text}`);
        reload();
        return;
      }
    }
    setBulk(`Scored ${todo.length} job${todo.length === 1 ? "" : "s"} with AI.`);
    reload();
  }

  const set = (patch: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setOffset(0);
  };

  const check = (key: "remote" | "verified" | "prefs" | "closed" | "recommended" | "saved", label: string) => (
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
            aria-label="Job recency"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="">Any posting date</option>
            <option value="1">Posted in the past 24 hours</option>
            <option value="discovered">First seen in the past 24 hours</option>
            <option value="3">Past 3 days</option>
            <option value="7">Past week</option>
            <option value="30">Past month</option>
          </select>
          <select
            disabled={Boolean(track)}
            value={track ? "internship" : filters.type}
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
          <select
            value={filters.sort}
            onChange={(e) => set({ sort: e.target.value as Filters["sort"] })}
            aria-label="Sort by"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
          >
            <option value="score">Best match</option>
            <option value="recent">Most recent</option>
          </select>
        </div>
        <div className="flex flex-wrap gap-4">
          {check("recommended", "Recommended")}
          {check("saved", "Saved")}
          {check("prefs", "Matches my preferences")}
          {check("remote", "Remote only")}
          {filters.days !== "discovered" && check("verified", "Verified posting date only")}
          {check("closed", "Include closed")}
        </div>
      </div>

      {filters.days === "discovered" && (
        <p className="text-xs text-slate-600">First seen tracks when JobApplier found a listing. A tracker can add an older posting today.</p>
      )}
      {lastUpdated && (
        <p className="text-xs text-slate-500">
          Refreshes every 30 seconds while open · Updated{" "}
          <time dateTime={lastUpdated.toISOString()}>{lastUpdated.toLocaleTimeString()}</time>
        </p>
      )}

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
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-xs text-slate-500">
              {page.total} job{page.total === 1 ? "" : "s"} · showing {offset + 1}–{offset + page.items.length}
            </p>
            <button
              type="button"
              onClick={scorePageWithAI}
              disabled={bulk !== null && bulk.startsWith("Scoring")}
              className="ml-auto flex items-center gap-2 rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
            >
              <Sparkles className="size-4" aria-hidden /> Score this page with AI
            </button>
          </div>
          {bulk && (
            <p role="status" className="text-sm text-slate-600">
              {bulk}
            </p>
          )}
          <ul className="space-y-2">
            {page.items.map((job) => (
              <JobRow key={job.id} job={job} onOpen={() => setOpenId(job.id)} onState={(st) => setState(job, st)} />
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

      {openId && <JobDrawer id={openId} onClose={() => setOpenId(null)} onChanged={reload} />}
    </div>
  );
}

function Tags({ job }: { job: Job }) {
  const tag = "rounded-full bg-slate-100 px-2 py-0.5 text-xs text-slate-600";
  return (
    <div className="mt-1 flex flex-wrap gap-1.5">
      {job.employment_type && <span className={tag}>{TYPE_LABELS[job.employment_type]}</span>}
      {job.match && job.match.eligibility_status !== "eligible" && (
        <span className={`rounded-full px-2 py-0.5 text-xs ${ELIGIBILITY_LABELS[job.match.eligibility_status].tone}`}>
          {ELIGIBILITY_LABELS[job.match.eligibility_status].label}
        </span>
      )}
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

function ScoreBadge({ match }: { match: MatchSummary | null }) {
  if (!match) return <span className="w-10 shrink-0" aria-hidden />;
  return (
    <span
      className={`flex size-10 shrink-0 flex-col items-center justify-center rounded-lg text-sm font-semibold ${scoreTone(match.score)}`}
      title={match.ai_score === null ? "Rules score" : match.ai_stale ? "AI-assisted score (out of date)" : "AI-assisted score"}
    >
      {match.score}
      {match.ai_score !== null && <Sparkles className="size-3" aria-label="AI-assisted" />}
    </span>
  );
}

function JobRow({ job, onOpen, onState }: { job: Job; onOpen: () => void; onState: (s: MatchSummary["state"]) => void }) {
  const m = job.match;
  const icon = "rounded-lg p-2 text-slate-500 hover:bg-slate-100";
  return (
    <li className={`flex items-start gap-3 rounded-xl border border-slate-200 bg-white p-3 ${m?.state === "dismissed" ? "opacity-60" : ""}`}>
      <ScoreBadge match={m} />
      <button type="button" onClick={onOpen} className="min-w-0 flex-1 text-left">
        <p className="truncate text-sm font-medium text-slate-900 hover:text-indigo-700">{job.title}</p>
        <p className="truncate text-sm text-slate-600">
          {job.company}
          {job.location ? ` · ${job.location}` : ""}
        </p>
        <Tags job={job} />
      </button>
      {m && (
        <div className="flex shrink-0">
          <button
            type="button"
            onClick={() => onState(m.state === "saved" ? "new" : "saved")}
            className={icon}
            aria-label={m.state === "saved" ? `Unsave ${job.title}` : `Save ${job.title}`}
            aria-pressed={m.state === "saved"}
          >
            {m.state === "saved" ? <BookmarkCheck className="size-4 text-indigo-600" aria-hidden /> : <Bookmark className="size-4" aria-hidden />}
          </button>
          <button
            type="button"
            onClick={() => onState(m.state === "dismissed" ? "new" : "dismissed")}
            className={icon}
            aria-label={m.state === "dismissed" ? `Restore ${job.title}` : `Hide ${job.title}`}
          >
            {m.state === "dismissed" ? <Undo2 className="size-4" aria-hidden /> : <EyeOff className="size-4" aria-hidden />}
          </button>
        </div>
      )}
      <ApplyLink url={job.application_url} />
    </li>
  );
}

function JobDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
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
            <MatchPanel jobId={job.id} onChanged={onChanged} />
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
