"use client";

import { useCallback, useEffect, useState } from "react";
import { Rss, Search, SlidersHorizontal } from "lucide-react";
import { JobList } from "@/components/jobs/job-list";
import { PreferencesPanel } from "@/components/jobs/preferences-panel";
import { SourcesPanel } from "@/components/jobs/sources-panel";

import { api } from "@/lib/api";
import type { FetchResult } from "@/lib/jobs";

type Tab = "jobs" | "sources" | "preferences";

const TABS: { id: Tab; label: string; icon: typeof Search }[] = [
  { id: "jobs", label: "Jobs", icon: Search },
  { id: "sources", label: "Boards you follow", icon: Rss },
  { id: "preferences", label: "Preferences", icon: SlidersHorizontal },
];

export function JobsWorkspace() {
  const [tab, setTab] = useState<Tab>("jobs");
  // Bumped whenever sources or preferences change so the job list reloads.
  const [version, setVersion] = useState(0);
  const changed = useCallback(() => setVersion((v) => v + 1), []);
  const [checkFailed, setCheckFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let checking = false;
    async function check() {
      if (checking || controller.signal.aborted) return;
      clearTimeout(timer);
      checking = true;
      try {
        if (!document.hidden) {
          const results = await api<FetchResult[]>("/jobs/live", {
            method: "POST",
            signal: controller.signal,
          });
          if (!controller.signal.aborted) {
            setCheckFailed(false);
            if (results.some((result) => result.fetched || result.source.last_fetched_at)) {
              changed();
            }
          }
        }
      } catch {
        if (!controller.signal.aborted) setCheckFailed(true);
      } finally {
        checking = false;
        if (!controller.signal.aborted) timer = setTimeout(check, 60_000);
      }
    }
    const onVisible = () => {
      if (!document.hidden) void check();
    };
    timer = setTimeout(check, 0);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [changed]);

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Job discovery sections" className="flex gap-1 border-b border-slate-200">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            role="tab"
            type="button"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-2 text-sm font-medium ${
              tab === id ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <Icon className="size-4" aria-hidden />
            {label}
          </button>
        ))}
      </div>

      {checkFailed && (
        <p role="status" className="text-sm text-amber-700">
          Board checks are temporarily unavailable. They will retry while this page is open.
        </p>
      )}
      <div role="tabpanel" hidden={tab !== "jobs"}>
        <JobList active={tab === "jobs"} version={version} onAddSources={() => setTab("sources")} />
      </div>
      <div role="tabpanel" hidden={tab !== "sources"}>
        <SourcesPanel version={version} onChanged={changed} />
      </div>
      <div role="tabpanel" hidden={tab !== "preferences"}>
        <PreferencesPanel onChanged={changed} />
      </div>
    </div>
  );
}
