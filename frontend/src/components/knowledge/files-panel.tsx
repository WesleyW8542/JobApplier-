"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { FilePlus, FileText, Folder, LayoutTemplate, Save, Trash2, Upload } from "lucide-react";
import { inputClass } from "@/components/form";
import { MarkdownPreview } from "@/components/knowledge/markdown-preview";
import { api, ApiError } from "@/lib/api";
import { MAX_UPLOAD_BYTES } from "@/lib/documents";
import {
  MAX_FILE_CHARS,
  splitPath,
  type ImportResult,
  type KnowledgeFile,
  type KnowledgeFileSummary,
} from "@/lib/knowledge";

type View = "edit" | "preview" | "split";
type Message = { tone: "error" | "ok"; text: string } | null;

const button =
  "inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60";

export function FilesPanel({
  selectedId,
  onSelect,
}: {
  selectedId: string | null;
  onSelect: (id: string | null) => void;
}) {
  const [files, setFiles] = useState<KnowledgeFileSummary[] | null>(null);
  const [file, setFile] = useState<KnowledgeFile | null>(null);
  const [draftPath, setDraftPath] = useState("");
  const [draft, setDraft] = useState("");
  const [view, setView] = useState<View>("split");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<Message>(null);
  const zipInput = useRef<HTMLInputElement>(null);

  const dirty = file !== null && (draft !== file.content || draftPath !== file.path);

  const refresh = useCallback(async () => {
    try {
      setFiles(await api<KnowledgeFileSummary[]>("/knowledge/files"));
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "Couldn’t load files." });
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    refresh();
  }, [refresh]);

  // Load the selected file (also when a search result opens one).
  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    api<KnowledgeFile>(`/knowledge/files/${selectedId}`)
      .then((f) => {
        if (cancelled) return;
        setFile(f);
        setDraft(f.content);
        setDraftPath(f.path);
      })
      .catch(() => !cancelled && onSelect(null));
    return () => {
      cancelled = true;
    };
  }, [selectedId, onSelect]);

  // Warn before closing the tab with unsaved edits.
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const tree = useMemo(() => {
    const groups = new Map<string, KnowledgeFileSummary[]>();
    for (const f of files ?? []) {
      const { folder } = splitPath(f.path);
      groups.set(folder, [...(groups.get(folder) ?? []), f]);
    }
    return [...groups.entries()].sort(([a], [b]) => (a === "" ? -1 : b === "" ? 1 : a.localeCompare(b)));
  }, [files]);

  function select(id: string) {
    if (id === selectedId) return;
    if (dirty && !window.confirm("Discard unsaved changes?")) return;
    onSelect(id);
  }

  async function run<T>(action: () => Promise<T>, ok?: (result: T) => string): Promise<T | undefined> {
    setBusy(true);
    setMessage(null);
    try {
      const result = await action();
      if (ok) setMessage({ tone: "ok", text: ok(result) });
      return result;
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof ApiError ? e.message : "Something went wrong." });
    } finally {
      setBusy(false);
    }
  }

  async function createFile() {
    if (dirty && !window.confirm("Discard unsaved changes?")) return;
    const path = window.prompt("File name. Use “/” for folders, e.g. “Projects/Job Tracker”.");
    if (!path?.trim()) return;
    const title = splitPath(path.trim()).name;
    const created = await run(() =>
      api<KnowledgeFile>("/knowledge/files", {
        method: "POST",
        body: JSON.stringify({ path, content: `# ${title}\n\n` }),
      }),
    );
    if (created) {
      await refresh();
      onSelect(created.id);
    }
  }

  async function save() {
    if (!file || !dirty || busy) return;
    const saved = await run(
      () =>
        api<KnowledgeFile>(`/knowledge/files/${file.id}`, {
          method: "PATCH",
          body: JSON.stringify({ path: draftPath, content: draft }),
        }),
      () => "Saved.",
    );
    if (saved) {
      setFile(saved);
      setDraftPath(saved.path);
      setDraft(saved.content);
      refresh();
    }
  }

  async function remove() {
    if (!file || !window.confirm(`Delete “${file.path}”? This can’t be undone.`)) return;
    const done = await run(
      () => api(`/knowledge/files/${file.id}`, { method: "DELETE" }).then(() => true),
      () => "File deleted.",
    );
    if (done) {
      setFile(null);
      onSelect(null);
      refresh();
    }
  }

  async function addTemplates() {
    const res = await run(
      () => api<{ created: string[] }>("/knowledge/templates", { method: "POST" }),
      (r) => (r.created.length ? `Added ${r.created.join(", ")}.` : "You already have every template."),
    );
    if (res) refresh();
  }

  async function importZip(zip: File) {
    if (zip.size > MAX_UPLOAD_BYTES) return setMessage({ tone: "error", text: "The archive is larger than 10 MB." });
    const form = new FormData();
    form.append("file", zip);
    const res = await run(
      () => api<ImportResult>("/knowledge/import", { method: "POST", body: form }),
      (r) =>
        [
          `Imported ${r.created.length} file${r.created.length === 1 ? "" : "s"}.`,
          r.skipped.length ? `Kept ${r.skipped.length} existing (not overwritten).` : "",
          r.rejected.length ? `Skipped ${r.rejected.length} unusable: ${r.rejected.slice(0, 5).join(", ")}${r.rejected.length > 5 ? "…" : ""}.` : "",
        ]
          .filter(Boolean)
          .join(" "),
    );
    if (res) refresh();
  }

  function onKeyDown(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      save();
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={button} onClick={createFile} disabled={busy}>
          <FilePlus className="size-4" aria-hidden /> New file
        </button>
        <button type="button" className={button} onClick={addTemplates} disabled={busy}>
          <LayoutTemplate className="size-4" aria-hidden /> Add starter templates
        </button>
        <button type="button" className={button} onClick={() => zipInput.current?.click()} disabled={busy}>
          <Upload className="size-4" aria-hidden /> Import .zip / Obsidian vault
        </button>
        <input
          ref={zipInput}
          type="file"
          accept=".zip,application/zip"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) importZip(f);
          }}
        />
        {message && (
          <p role="status" className={`text-sm ${message.tone === "error" ? "text-rose-600" : "text-emerald-700"}`}>
            {message.text}
          </p>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <nav aria-label="Knowledge files" className="rounded-xl border border-slate-200 bg-white p-2">
          {files === null ? (
            <p className="p-2 text-sm text-slate-500">Loading…</p>
          ) : files.length === 0 ? (
            <div className="space-y-2 p-2 text-sm text-slate-500">
              <p>No notes yet.</p>
              <p>Start with the templates, or import an existing Obsidian vault as a .zip.</p>
            </div>
          ) : (
            <ul className="space-y-2">
              {tree.map(([folder, items]) => (
                <li key={folder || "/"}>
                  {folder && (
                    <p className="flex items-center gap-1.5 px-2 py-1 text-xs font-semibold tracking-wide text-slate-500 uppercase">
                      <Folder className="size-3.5" aria-hidden /> {folder}
                    </p>
                  )}
                  <ul>
                    {items.map((f) => (
                      <li key={f.id}>
                        <button
                          type="button"
                          onClick={() => select(f.id)}
                          aria-current={f.id === selectedId ? "true" : undefined}
                          className={`flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-sm ${
                            f.id === selectedId ? "bg-indigo-50 text-indigo-700" : "text-slate-700 hover:bg-slate-50"
                          } ${folder ? "pl-5" : ""}`}
                        >
                          <FileText className="size-4 shrink-0" aria-hidden />
                          <span className="truncate">{splitPath(f.path).name}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </nav>

        {file ? (
          <section className="min-w-0 rounded-xl border border-slate-200 bg-white" onKeyDown={onKeyDown}>
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-3">
              <label htmlFor="kb-path" className="sr-only">File path</label>
              <input
                id="kb-path"
                value={draftPath}
                onChange={(e) => setDraftPath(e.target.value)}
                className={`${inputClass} max-w-md flex-1 font-mono`}
              />
              <div role="group" aria-label="Editor view" className="flex rounded-md border border-slate-300 p-0.5">
                {(["edit", "split", "preview"] as View[]).map((v) => (
                  <button
                    key={v}
                    type="button"
                    aria-pressed={view === v}
                    onClick={() => setView(v)}
                    className={`rounded px-2.5 py-1 text-xs font-medium capitalize ${
                      view === v ? "bg-slate-800 text-white" : "text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {v}
                  </button>
                ))}
              </div>
              <div className="ml-auto flex items-center gap-2">
                <span className="text-xs text-slate-500">{dirty ? "Unsaved changes" : "Saved"}</span>
                <button
                  type="button"
                  onClick={save}
                  disabled={!dirty || busy}
                  className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
                >
                  <Save className="size-4" aria-hidden /> Save
                </button>
                <button type="button" onClick={remove} className={button} aria-label="Delete file">
                  <Trash2 className="size-4" aria-hidden />
                </button>
              </div>
            </div>
            <div className={`grid min-h-[28rem] ${view === "split" ? "md:grid-cols-2 md:divide-x" : ""} divide-slate-200`}>
              {view !== "preview" && (
                <div className="flex flex-col">
                  <label htmlFor="kb-editor" className="sr-only">Markdown</label>
                  <textarea
                    id="kb-editor"
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    spellCheck
                    className="min-h-[28rem] flex-1 resize-y p-4 font-mono text-sm leading-6 focus:outline-none"
                  />
                  <p className={`border-t border-slate-100 px-4 py-1 text-right text-xs ${draft.length > MAX_FILE_CHARS ? "text-rose-600" : "text-slate-400"}`}>
                    {draft.length.toLocaleString()} / {MAX_FILE_CHARS.toLocaleString()} · Ctrl+S to save
                  </p>
                </div>
              )}
              {view !== "edit" && (
                <div className="overflow-auto p-4">
                  <MarkdownPreview source={draft} />
                </div>
              )}
            </div>
          </section>
        ) : (
          <section className="flex min-h-[20rem] items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-slate-500">
            <div className="max-w-sm space-y-2">
              <p className="font-medium text-slate-700">Write down what you want applications to draw on.</p>
              <p>
                Experience, projects, stories and preferences. Answers are only ever built from these notes and
                your profile, and each answer shows which note it came from.
              </p>
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
