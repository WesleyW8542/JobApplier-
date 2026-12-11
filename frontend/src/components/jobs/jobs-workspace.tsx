"use client";

import { useState } from "react";
import { Rss, Search, SlidersHorizontal } from "lucide-react";
import { JobList } from "@/components/jobs/job-list";
import { PreferencesPanel } from "@/components/jobs/preferences-panel";
import { SourcesPanel } from "@/components/jobs/sources-panel";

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
  const changed = () => setVersion((v) => v + 1);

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

      <div role="tabpanel" hidden={tab !== "jobs"}>
        <JobList version={version} onAddSources={() => setTab("sources")} />
      </div>
      <div role="tabpanel" hidden={tab !== "sources"}>
        <SourcesPanel onChanged={changed} />
      </div>
      <div role="tabpanel" hidden={tab !== "preferences"}>
        <PreferencesPanel onChanged={changed} />
      </div>
    </div>
  );
}
