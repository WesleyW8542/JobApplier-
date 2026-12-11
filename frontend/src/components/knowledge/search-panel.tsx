"use client";

import { useState, type FormEvent } from "react";
import { FileText, Search } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import type { SearchHit } from "@/lib/knowledge";

/** Postgres marks matched words with «…»; render them as <mark> without any HTML injection. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(«[^»]*»)/g);
  return (
    <p className="text-sm text-slate-600">
      {parts.map((p, i) =>
        p.startsWith("«") && p.endsWith("»") ? (
          <mark key={i} className="rounded bg-amber-100 px-0.5 text-slate-900">
            {p.slice(1, -1)}
          </mark>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </p>
  );
}

export function SearchPanel({ onOpen }: { onOpen: (fileId: string) => void }) {
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function search(e: FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setBusy(true);
    setError(null);
    try {
      setHits(await api<SearchHit[]>(`/knowledge/search?${new URLSearchParams({ q: query, k: "8" })}`));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <form onSubmit={search} className="flex gap-2">
        <label htmlFor="kb-search" className="sr-only">Question</label>
        <input
          id="kb-search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          maxLength={1000}
          placeholder="Try an application question, e.g. “Describe a technical challenge you solved”"
          className={inputClass}
        />
        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
        >
          <Search className="size-4" aria-hidden /> Search
        </button>
      </form>
      <p className="text-xs text-slate-500">
        This is exactly what the assistant will see when answering a question: only these sections, never your
        whole knowledge base.
      </p>
      {error && <p className="text-sm text-rose-600">{error}</p>}
      {hits !== null &&
        (hits.length === 0 ? (
          <p className="text-sm text-slate-500">No matching notes. Questions like this would go to your clarification inbox.</p>
        ) : (
          <ol className="space-y-3">
            {hits.map((h) => (
              <li key={h.chunk_id} className="rounded-xl border border-slate-200 bg-white p-4">
                <div className="mb-1 flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => onOpen(h.file_id)}
                    className="flex min-w-0 items-center gap-1.5 text-sm font-medium text-indigo-700 hover:underline"
                  >
                    <FileText className="size-4 shrink-0" aria-hidden />
                    <span className="truncate">
                      {h.file_path} › {h.heading}
                    </span>
                  </button>
                  <span className="shrink-0 text-xs text-slate-400" title="Relevance (0–1)">
                    {h.score.toFixed(2)}
                  </span>
                </div>
                <Snippet text={h.snippet} />
              </li>
            ))}
          </ol>
        ))}
    </div>
  );
}
