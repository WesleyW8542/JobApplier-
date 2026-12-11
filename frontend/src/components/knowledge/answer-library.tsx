"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Building2, History, Plus, RotateCcw, Trash2 } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import {
  CATEGORY_LABELS,
  type Answer,
  type AnswerCategory,
  type AnswerDetail,
  type AnswerSuggestion,
} from "@/lib/knowledge";

type Draft = { question: string; category: AnswerCategory; company: string; answer: string };
const EMPTY: Draft = { question: "", category: "other", company: "", answer: "" };

export function AnswerLibrary() {
  const [answers, setAnswers] = useState<Answer[] | null>(null);
  const [filter, setFilter] = useState<AnswerCategory | "all">("all");
  const [editing, setEditing] = useState<AnswerDetail | "new" | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setAnswers(await api<Answer[]>("/answers"));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t load answers.");
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    refresh();
  }, [refresh]);

  function startNew() {
    setEditing("new");
    setDraft(EMPTY);
    setError(null);
  }

  async function open(id: string) {
    setError(null);
    try {
      const detail = await api<AnswerDetail>(`/answers/${id}`);
      setEditing(detail);
      setDraft({ question: detail.question, category: detail.category, company: detail.company ?? "", answer: detail.answer });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn’t open answer.");
    }
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const company = draft.company.trim();
      const saved =
        editing === "new"
          ? await api<AnswerDetail>("/answers", {
              method: "POST",
              body: JSON.stringify({ ...draft, company: company || null }),
            })
          : await api<AnswerDetail>(`/answers/${(editing as AnswerDetail).id}`, {
              method: "PATCH",
              body: JSON.stringify({
                question: draft.question,
                category: draft.category,
                answer: draft.answer,
                ...(company ? { company } : { clear_company: true }),
              }),
            });
      setEditing(saved);
      refresh();
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) {
        setError(Object.entries(err.fieldErrors).map(([f, m]) => `${f}: ${m}`).join(" · "));
      } else {
        setError(err instanceof ApiError ? err.message : "Couldn’t save.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function restore(version: number) {
    if (editing === "new" || !editing) return;
    const saved = await api<AnswerDetail>(`/answers/${editing.id}/versions/${version}/restore`, { method: "POST" });
    setEditing(saved);
    setDraft((d) => ({ ...d, answer: saved.answer }));
    refresh();
  }

  async function remove() {
    if (editing === "new" || !editing) return;
    if (!window.confirm("Delete this answer and its history?")) return;
    await api(`/answers/${editing.id}`, { method: "DELETE" });
    setEditing(null);
    refresh();
  }

  const shown = (answers ?? []).filter((a) => filter === "all" || a.category === filter);

  return (
    <div className="space-y-6">
      <div className="grid gap-4 lg:grid-cols-[22rem_1fr]">
        <section className="space-y-3">
          <div className="flex items-center gap-2">
            <label htmlFor="ans-filter" className="sr-only">Category</label>
            <select
              id="ans-filter"
              value={filter}
              onChange={(e) => setFilter(e.target.value as AnswerCategory | "all")}
              className={`${inputClass} flex-1`}
            >
              <option value="all">All categories</option>
              {Object.entries(CATEGORY_LABELS).map(([v, l]) => (
                <option key={v} value={v}>{l}</option>
              ))}
            </select>
            <button
              type="button"
              onClick={startNew}
              className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-2 text-sm font-medium whitespace-nowrap text-white hover:bg-indigo-500"
            >
              <Plus className="size-4" aria-hidden /> New answer
            </button>
          </div>
          {answers === null ? (
            <p className="text-sm text-slate-500">Loading…</p>
          ) : shown.length === 0 ? (
            <p className="rounded-xl border border-dashed border-slate-300 bg-white p-4 text-sm text-slate-500">
              No saved answers{filter === "all" ? "" : " in this category"}. Answers you confirm are saved here so
              the same question never has to be answered twice.
            </p>
          ) : (
            <ul className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
              {shown.map((a) => (
                <li key={a.id}>
                  <button
                    type="button"
                    onClick={() => open(a.id)}
                    className={`w-full p-3 text-left hover:bg-slate-50 ${editing !== "new" && editing?.id === a.id ? "bg-indigo-50" : ""}`}
                  >
                    <p className="line-clamp-2 text-sm font-medium text-slate-800">{a.question}</p>
                    <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      <span>{CATEGORY_LABELS[a.category]}</span>
                      {a.company && (
                        <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-1.5 text-amber-800">
                          <Building2 className="size-3" aria-hidden /> {a.company} only
                        </span>
                      )}
                      <span>v{a.version}</span>
                    </p>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>

        {editing ? (
          <form onSubmit={save} className="space-y-4 rounded-xl border border-slate-200 bg-white p-4">
            <div>
              <label htmlFor="ans-q" className="mb-1 block text-sm font-medium text-slate-700">Question</label>
              <input
                id="ans-q"
                required
                minLength={3}
                maxLength={1000}
                value={draft.question}
                onChange={(e) => setDraft({ ...draft, question: e.target.value })}
                className={inputClass}
              />
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="ans-cat" className="mb-1 block text-sm font-medium text-slate-700">Category</label>
                <select
                  id="ans-cat"
                  value={draft.category}
                  onChange={(e) => setDraft({ ...draft, category: e.target.value as AnswerCategory })}
                  className={inputClass}
                >
                  {Object.entries(CATEGORY_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>{l}</option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="ans-co" className="mb-1 block text-sm font-medium text-slate-700">Company (optional)</label>
                <input
                  id="ans-co"
                  maxLength={200}
                  value={draft.company}
                  onChange={(e) => setDraft({ ...draft, company: e.target.value })}
                  placeholder="Leave blank to reuse anywhere"
                  className={inputClass}
                />
                <p className="mt-1 text-xs text-slate-500">If set, this answer is only ever suggested for that company.</p>
              </div>
            </div>
            <div>
              <label htmlFor="ans-a" className="mb-1 block text-sm font-medium text-slate-700">Answer</label>
              <textarea
                id="ans-a"
                required
                maxLength={10000}
                rows={8}
                value={draft.answer}
                onChange={(e) => setDraft({ ...draft, answer: e.target.value })}
                className={inputClass}
              />
            </div>
            {error && <p className="text-sm text-rose-600">{error}</p>}
            <div className="flex items-center gap-2">
              <button
                type="submit"
                disabled={busy}
                className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
              >
                {editing === "new" ? "Save answer" : "Save changes"}
              </button>
              <button type="button" onClick={() => setEditing(null)} className="rounded-md px-3 py-2 text-sm text-slate-600 hover:bg-slate-100">
                Close
              </button>
              {editing !== "new" && (
                <button type="button" onClick={remove} className="ml-auto inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-sm text-rose-600 hover:bg-rose-50">
                  <Trash2 className="size-4" aria-hidden /> Delete
                </button>
              )}
            </div>

            {editing !== "new" && editing.versions.length > 1 && (
              <details className="rounded-lg border border-slate-200 p-3">
                <summary className="flex cursor-pointer items-center gap-1.5 text-sm font-medium text-slate-700">
                  <History className="size-4" aria-hidden /> Version history ({editing.versions.length})
                </summary>
                <ol className="mt-3 space-y-3">
                  {editing.versions.map((v) => (
                    <li key={v.version} className="text-sm">
                      <div className="mb-1 flex items-center gap-2 text-xs text-slate-500">
                        <span className="font-medium">v{v.version}</span>
                        <span>{new Date(v.created_at).toLocaleString()}</span>
                        {v.version === editing.version ? (
                          <span className="text-emerald-700">current</span>
                        ) : (
                          <button type="button" onClick={() => restore(v.version)} className="inline-flex items-center gap-1 text-indigo-600 hover:underline">
                            <RotateCcw className="size-3" aria-hidden /> Restore
                          </button>
                        )}
                      </div>
                      <p className="line-clamp-3 whitespace-pre-wrap text-slate-600">{v.answer}</p>
                    </li>
                  ))}
                </ol>
              </details>
            )}
          </form>
        ) : (
          <section className="flex items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
            Select an answer to edit it, or add a new one.
          </section>
        )}
      </div>

      <SuggestTester />
    </div>
  );
}

/** Lets the user see which saved answers would be offered for a question at a company. */
function SuggestTester() {
  const [question, setQuestion] = useState("");
  const [company, setCompany] = useState("");
  const [results, setResults] = useState<AnswerSuggestion[] | null>(null);

  async function run(e: FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    const params = new URLSearchParams({ question });
    if (company.trim()) params.set("company", company.trim());
    setResults(await api<AnswerSuggestion[]>(`/answers/suggest?${params}`).catch(() => []));
  }

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <h2 className="text-sm font-semibold text-slate-800">Test reuse</h2>
      <p className="text-xs text-slate-500">
        See which saved answers would be suggested for a question. Company-specific answers only appear for their
        company.
      </p>
      <form onSubmit={run} className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="sg-q" className="sr-only">Question</label>
        <input id="sg-q" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={1000} placeholder="Question" className={inputClass} />
        <label htmlFor="sg-c" className="sr-only">Company</label>
        <input id="sg-c" value={company} onChange={(e) => setCompany(e.target.value)} maxLength={200} placeholder="Company (optional)" className={`${inputClass} sm:w-56`} />
        <button type="submit" className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
          Check
        </button>
      </form>
      {results !== null &&
        (results.length === 0 ? (
          <p className="text-sm text-slate-500">No saved answer would be suggested.</p>
        ) : (
          <ul className="space-y-2">
            {results.map((r) => (
              <li key={r.id} className="rounded-lg bg-slate-50 p-3 text-sm">
                <p className="font-medium text-slate-800">
                  {r.question} <span className="text-xs font-normal text-slate-400">({r.score.toFixed(2)})</span>
                </p>
                <p className="line-clamp-2 text-slate-600">{r.answer}</p>
              </li>
            ))}
          </ul>
        ))}
    </section>
  );
}
