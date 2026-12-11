"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw, Trash2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { SOURCE_INFO, type FetchResult, type InternshipTrack, type JobSource, type SourceKind } from "@/lib/jobs";

const TECH_BOARDS = [
  { company: "Anthropic", kind: "greenhouse", identifier: "anthropic" },
  { company: "Astranis", kind: "greenhouse", identifier: "astranis" },
  { company: "Cloudflare", kind: "greenhouse", identifier: "cloudflare" },
  { company: "Figma", kind: "greenhouse", identifier: "figma" },
  { company: "IMC Trading", kind: "greenhouse", identifier: "imc" },
  { company: "Notion", kind: "ashby", identifier: "notion" },
  { company: "Nuro", kind: "greenhouse", identifier: "nuro" },
  { company: "OpenAI", kind: "ashby", identifier: "openai" },
  { company: "Ramp", kind: "ashby", identifier: "ramp" },
  { company: "Stripe", kind: "greenhouse", identifier: "stripe" },
  { company: "Vercel", kind: "ashby", identifier: "vercel" },
] as const satisfies readonly { company: string; kind: SourceKind; identifier: string }[];

const INTERNSHIP_FEEDS: {
  company: string;
  kind: SourceKind;
  identifier: string;
  tracks: InternshipTrack[];
  roles: string;
}[] = [
  {
    company: "Simplify / Pitt CSC",
    kind: "simplify",
    identifier: "Summer2027-Internships",
    tracks: [],
    roles: "Software engineering, data science, AI/ML, product management, hardware, quant trading",
  },
  {
    company: "Jobright Software Engineering",
    kind: "jobright",
    identifier: "2026-Software-Engineer-Internship",
    tracks: ["software"],
    roles: "Software development, backend, full stack, embedded software",
  },
  {
    company: "Jobright Data Analysis",
    kind: "jobright",
    identifier: "2026-Data-Analysis-Internship",
    tracks: ["data"],
    roles: "Data analysis, analytics, business intelligence, data science",
  },
  {
    company: "Jobright Product Management",
    kind: "jobright",
    identifier: "2026-Product-Management-Internship",
    tracks: ["product"],
    roles: "Product management, analytics",
  },
  {
    company: "Jobright Engineering",
    kind: "jobright",
    identifier: "2026-Engineer-Internship",
    tracks: ["hardware", "security"],
    roles: "Mechanical engineering, electrical engineering, hardware, cybersecurity",
  },
  {
    company: "Internship Radar",
    kind: "radar",
    identifier: "internship-radar",
    tracks: ["software", "data", "hardware", "security", "product", "quant"],
    roles: "Software engineering, data science, AI/ML, product design, robotics, cybersecurity, quant trading",
  },
];

export function SourcesPanel({ track, version, onChanged }: {
  track: InternshipTrack | "";
  version: number;
  onChanged: () => void;
}) {
  const [boardSearch, setBoardSearch] = useState("");
  const [sources, setSources] = useState<JobSource[] | null>(null);
  const [kind, setKind] = useState<SourceKind>("greenhouse");
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ text: string; bad?: boolean } | null>(null);

  const refresh = useCallback(async () => {
    try {
      setSources(await api<JobSource[]>("/jobs/sources"));
    } catch (e) {
      setNotice({ text: e instanceof Error ? e.message : "Couldn’t load your boards.", bad: true });
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    refresh();
  }, [refresh, version]);

  async function run(key: string, action: () => Promise<string | void>) {
    setBusy(key);
    setNotice(null);
    try {
      const text = await action();
      if (text) setNotice({ text });
      await refresh();
      onChanged();
    } catch (e) {
      setNotice({ text: e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong.", bad: true });
    } finally {
      setBusy(null);
    }
  }

  const describe = (r: FetchResult) =>
    `${r.source.label ?? r.source.identifier}: ${r.message}` +
    (r.new_jobs ? ` ${r.new_jobs} new.` : "") +
    (r.closed_jobs ? ` ${r.closed_jobs} no longer listed.` : "");

  function follow(boardKind: SourceKind, boardIdentifier: string, clearInput = false) {
    run("add", async () => {
      const source = await api<JobSource>("/jobs/sources", {
        method: "POST",
        body: JSON.stringify({ kind: boardKind, identifier: boardIdentifier }),
      });
      if (clearInput) setIdentifier("");
      const result = await api<FetchResult>(`/jobs/sources/${source.id}/fetch`, { method: "POST" });
      return describe(result);
    });
  }

  function add(e: React.FormEvent) {
    e.preventDefault();
    if (identifier.trim()) follow(kind, identifier, true);
  }

  const fetchOne = (s: JobSource) =>
    run(s.id, async () => describe(await api<FetchResult>(`/jobs/sources/${s.id}/fetch`, { method: "POST" })));
  const fetchAll = () =>
    run("all", async () => {
      const results = await api<FetchResult[]>("/jobs/fetch", { method: "POST" });
      return results.length ? results.map(describe).join(" ") : "No enabled boards to check.";
    });
  const toggle = (s: JobSource) =>
    run(s.id, async () => {
      await api(`/jobs/sources/${s.id}`, { method: "PATCH", body: JSON.stringify({ enabled: !s.enabled }) });
    });
  const remove = (s: JobSource) =>
    run(s.id, async () => {
      await api(`/jobs/sources/${s.id}`, { method: "DELETE" });
    });

  const boards = TECH_BOARDS.filter((board) =>
    board.company.toLowerCase().includes(boardSearch.trim().toLowerCase()),
  );

  const trackers = INTERNSHIP_FEEDS.filter((feed) =>
    !track || track === "all" || !feed.tracks.length || feed.tracks.includes(track),
  );

  function sourceRow(board: { company: string; kind: SourceKind; identifier: string; roles?: string }) {
    const followed = sources?.some((source) =>
      source.kind === board.kind && source.identifier === board.identifier
    );
    return (
      <li key={board.company} className="flex items-center justify-between gap-3 py-2 text-sm">
        <div>
          <span>{board.company} <span className="text-xs text-slate-500">· {SOURCE_INFO[board.kind].label}</span></span>
          {board.roles && <p className="mt-0.5 text-xs text-slate-600">{board.roles}</p>}
        </div>
        <button
          type="button"
          aria-label={followed ? `Following ${board.company}` : `Follow ${board.company}`}
          disabled={!sources || followed || busy !== null}
          onClick={() => follow(board.kind, board.identifier)}
          className="rounded-md border border-slate-300 px-3 py-1 hover:bg-slate-50 disabled:opacity-50"
        >
          {followed ? "Following" : "Follow"}
        </button>
      </li>
    );
  }

  return (
    <div className="space-y-6">
      <section className="space-y-2 rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-800">GitHub internship trackers</h2>
        <ul className="divide-y divide-slate-100">{trackers.map(sourceRow)}</ul>
      </section>
      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-800">Find tech company boards</h2>
        <input
          aria-label="Search tech company boards"
          placeholder="Search by company name"
          value={boardSearch}
          onChange={(event) => setBoardSearch(event.target.value)}
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
        {boards.length === 0 && (
          <p className="text-sm text-slate-600">No match in this directory. Add a supported board below.</p>
        )}
        <ul className="divide-y divide-slate-100">
          {boards.map(sourceRow)}
        </ul>
      </section>
      <form onSubmit={add} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-800">Follow a job board</h2>
        <p className="text-sm text-slate-600">
          Paste a supported company careers link, board name, or tracker repository URL.
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value as SourceKind)}
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            aria-label="Board type"
          >
            {(Object.keys(SOURCE_INFO) as SourceKind[]).map((k) => (
              <option key={k} value={k}>
                {SOURCE_INFO[k].label}
              </option>
            ))}
          </select>
          <input
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder={SOURCE_INFO[kind].placeholder}
            maxLength={500}
            aria-label="Board link or name"
            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
          />
          <button
            type="submit"
            disabled={busy !== null || !identifier.trim()}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {busy === "add" ? "Adding…" : "Follow"}
          </button>
        </div>
        <p className="text-xs text-slate-500">{SOURCE_INFO[kind].help}</p>
      </form>

      {notice && (
        <p role="status" className={`text-sm ${notice.bad ? "text-rose-600" : "text-slate-600"}`}>
          {notice.text}
        </p>
      )}

      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-800">Boards you follow</h2>
          {sources && sources.length > 0 && (
            <button
              type="button"
              onClick={fetchAll}
              disabled={busy !== null}
              className="flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50"
            >
              <RefreshCw className={`size-4 ${busy === "all" ? "animate-spin" : ""}`} aria-hidden /> Check all now
            </button>
          )}
        </div>
        {!sources && <p className="text-sm text-slate-500">Loading…</p>}
        {sources?.length === 0 && (
          <p className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
            You don’t follow any boards yet.
          </p>
        )}
        <ul className="space-y-2">
          {sources?.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-3">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-slate-800">
                  {s.label ?? s.identifier}{" "}
                  <span className="font-normal text-slate-500">
                    · {SOURCE_INFO[s.kind].label} · {s.identifier}
                  </span>
                </p>
                <p className={`text-xs ${s.last_status === "error" ? "text-rose-600" : "text-slate-500"}`}>
                  {s.last_status === "error"
                    ? s.last_error
                    : s.last_fetched_at
                      ? `${s.job_count} open postings · checked ${new Date(s.last_fetched_at).toLocaleString()}`
                      : "Not checked yet"}
                </p>
              </div>
              <label className="flex items-center gap-2 text-xs text-slate-600">
                <input
                  type="checkbox"
                  checked={s.enabled}
                  onChange={() => toggle(s)}
                  disabled={busy !== null}
                  className="size-4 rounded border-slate-300 text-indigo-600"
                />
                Show jobs
              </label>
              <button
                type="button"
                onClick={() => fetchOne(s)}
                disabled={busy !== null}
                className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 disabled:opacity-50"
                aria-label={`Check ${s.label ?? s.identifier} now`}
              >
                <RefreshCw className={`size-4 ${busy === s.id ? "animate-spin" : ""}`} aria-hidden />
              </button>
              <button
                type="button"
                onClick={() => remove(s)}
                disabled={busy !== null}
                className="rounded-lg p-2 text-slate-500 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                aria-label={`Stop following ${s.label ?? s.identifier}`}
              >
                <Trash2 className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
