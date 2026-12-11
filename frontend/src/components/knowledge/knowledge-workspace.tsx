"use client";

import { useState } from "react";
import { BookOpen, Library, Search } from "lucide-react";
import { AnswerLibrary } from "@/components/knowledge/answer-library";
import { FilesPanel } from "@/components/knowledge/files-panel";
import { SearchPanel } from "@/components/knowledge/search-panel";

type Tab = "files" | "search" | "answers";

const TABS: { id: Tab; label: string; icon: typeof BookOpen }[] = [
  { id: "files", label: "Files", icon: BookOpen },
  { id: "search", label: "Search", icon: Search },
  { id: "answers", label: "Answer library", icon: Library },
];

export function KnowledgeWorkspace() {
  const [tab, setTab] = useState<Tab>("files");
  // Lifted so a search result can open its file in the Files tab.
  const [selectedId, setSelectedId] = useState<string | null>(null);

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Knowledge base sections" className="flex gap-1 border-b border-slate-200">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            role="tab"
            type="button"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={`-mb-px flex items-center gap-2 border-b-2 px-3 py-2 text-sm font-medium ${
              tab === id
                ? "border-indigo-600 text-indigo-700"
                : "border-transparent text-slate-500 hover:text-slate-800"
            }`}
          >
            <Icon className="size-4" aria-hidden />
            {label}
          </button>
        ))}
      </div>

      {/* Panels stay mounted so switching tabs never drops unsaved edits. */}
      <div role="tabpanel" hidden={tab !== "files"}>
        <FilesPanel selectedId={selectedId} onSelect={setSelectedId} />
      </div>
      <div role="tabpanel" hidden={tab !== "search"}>
        <SearchPanel
          onOpen={(id) => {
            setSelectedId(id);
            setTab("files");
          }}
        />
      </div>
      <div role="tabpanel" hidden={tab !== "answers"}>
        <AnswerLibrary />
      </div>
    </div>
  );
}
