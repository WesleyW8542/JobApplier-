"use client";

import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { ExternalLink, FileText, RefreshCw, Sparkles, Star, Trash2, Upload } from "lucide-react";
import { ExtractionReview } from "@/components/documents/extraction-review";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import {
  KIND_LABELS,
  MAX_UPLOAD_BYTES,
  formatBytes,
  type DocumentDetail,
  type DocumentKind,
  type DocumentSummary,
} from "@/lib/documents";

export function DocumentsManager() {
  const [docs, setDocs] = useState<DocumentSummary[] | null>(null);
  const [kind, setKind] = useState<DocumentKind>("resume");
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [message, setMessage] = useState<{ tone: "error" | "ok"; text: string } | null>(null);
  const [reviewing, setReviewing] = useState<DocumentDetail | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const replaceInput = useRef<HTMLInputElement>(null);
  const replaceTarget = useRef<string | null>(null);
  const slotKind = useRef<DocumentKind | null>(null);

  function uploadTo(slot: DocumentKind) {
    slotKind.current = slot;
    fileInput.current?.click();
  }

  const refresh = useCallback(async () => {
    try {
      setDocs(await api<DocumentSummary[]>("/documents"));
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "Couldn’t load documents." });
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- initial fetch
    refresh();
  }, [refresh]);

  function precheck(file: File): string | null {
    if (file.size > MAX_UPLOAD_BYTES) return `“${file.name}” is larger than 10 MB.`;
    if (!/\.(pdf|docx)$/i.test(file.name)) return "Only PDF and Word (.docx) files are supported.";
    return null;
  }

  async function send(file: File, path: string, method: "POST" | "PUT", extra?: Record<string, string>) {
    const problem = precheck(file);
    if (problem) return setMessage({ tone: "error", text: problem });
    const form = new FormData();
    form.append("file", file);
    for (const [k, v] of Object.entries(extra ?? {})) form.append(k, v);
    setBusy(true);
    setMessage(null);
    try {
      const doc = await api<DocumentDetail>(path, { method, body: form });
      await refresh();
      const ex = doc.extraction;
      const hasSuggestions =
        ex &&
        (ex.skills.length || ex.education.length || ex.experiences?.length || ex.projects?.length ||
          ex.email || ex.full_name || ex.gpa || ex.warnings.length);
      if (hasSuggestions) setReviewing(doc);
      setMessage({ tone: "ok", text: `${file.name} uploaded.${hasSuggestions ? " Review the suggestions below." : ""}` });
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof ApiError ? e.message : "Upload failed." });
    } finally {
      setBusy(false);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) send(file, "/documents", "POST", { kind });
  }

  async function openReview(id: string) {
    try {
      setReviewing(await api<DocumentDetail>(`/documents/${id}`));
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "Couldn’t open document." });
    }
  }

  async function readAgain(id: string) {
    try {
      setReviewing(await api<DocumentDetail>(`/documents/${id}/extract`, { method: "POST" }));
      await refresh();
    } catch (e) {
      setMessage({ tone: "error", text: e instanceof Error ? e.message : "Couldn’t read the document again." });
    }
  }

  async function setDefault(id: string) {
    await api(`/documents/${id}`, { method: "PATCH", body: JSON.stringify({ is_default: true }) });
    refresh();
  }

  async function rename(doc: DocumentSummary) {
    const label = window.prompt("Name this document (e.g. “SWE resume v2”)", doc.label ?? "");
    if (label === null) return;
    await api(`/documents/${doc.id}`, { method: "PATCH", body: JSON.stringify({ label }) });
    refresh();
  }

  async function remove(doc: DocumentSummary) {
    if (!window.confirm(`Delete “${doc.label ?? doc.filename}”? This can’t be undone.`)) return;
    await api(`/documents/${doc.id}`, { method: "DELETE" });
    if (reviewing?.id === doc.id) setReviewing(null);
    refresh();
  }

  return (
    <div className="space-y-6">
      <section
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-xl border-2 border-dashed bg-white p-6 transition-colors ${dragging ? "border-indigo-400 bg-indigo-50/40" : "border-slate-300"}`}
      >
        <div className="flex flex-col items-center gap-4 text-center sm:flex-row sm:text-left">
          <div className="flex size-12 shrink-0 items-center justify-center rounded-full bg-indigo-50 text-indigo-600">
            <Upload className="size-5" aria-hidden />
          </div>
          <div className="flex-1">
            <p className="text-sm font-medium text-slate-900">Drop a PDF or Word file here</p>
            <p className="text-sm text-slate-500">Up to 10 MB. We’ll read it and suggest profile details for you to review.</p>
          </div>
          <div className="flex items-center gap-2">
            <label className="sr-only" htmlFor="doc-kind">Document type</label>
            <select id="doc-kind" value={kind} onChange={(e) => setKind(e.target.value as DocumentKind)} className={`${inputClass} w-auto`}>
              {Object.entries(KIND_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={() => fileInput.current?.click()}
              className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium whitespace-nowrap text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              {busy ? "Uploading…" : "Choose file"}
            </button>
          </div>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            const chosen = slotKind.current ?? kind;
            slotKind.current = null;
            e.target.value = "";
            if (f) send(f, "/documents", "POST", { kind: chosen });
          }}
        />
        <input
          ref={replaceInput}
          type="file"
          accept=".pdf,.docx"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f && replaceTarget.current) send(f, `/documents/${replaceTarget.current}/file`, "PUT");
          }}
        />
      </section>

      <section aria-labelledby="slots-title" className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 id="slots-title" className="font-medium text-slate-900">Attached to applications</h2>
        <p className="mt-1 text-sm text-slate-500">
          Forms that ask for a résumé or transcript get your default file. A transcript is only sent when the form asks for one.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {(["resume", "transcript"] as const).map((slot) => {
            const current = docs?.find((d) => d.kind === slot && d.is_default);
            return (
              <div key={slot} className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 p-3">
                <div className="min-w-0">
                  <p className="text-sm font-medium text-slate-900">{KIND_LABELS[slot]}</p>
                  <p className="truncate text-sm text-slate-500">
                    {docs === null ? "Loading…" : current ? (current.label ?? current.filename) : "Not uploaded"}
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (!current) return uploadTo(slot);
                    replaceTarget.current = current.id; // keeps it the default
                    replaceInput.current?.click();
                  }}
                  className="shrink-0 rounded-md border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-60"
                >
                  {current ? "Replace" : "Upload"}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      {message && (
        <p role={message.tone === "error" ? "alert" : "status"} className={`rounded-md px-4 py-2.5 text-sm ${message.tone === "error" ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>
          {message.text}
        </p>
      )}

      {reviewing && (
        <ExtractionReview
          key={reviewing.id + reviewing.updated_at}
          doc={reviewing}
          onClose={() => setReviewing(null)}
          onDone={() => {
            setReviewing(null);
            setMessage({ tone: "ok", text: "Done. Your profile has been updated where you chose." });
            refresh();
          }}
        />
      )}

      <section className="rounded-xl border border-slate-200 bg-white">
        <h2 className="border-b border-slate-200 px-5 py-4 text-sm font-semibold text-slate-900">Your documents</h2>
        {docs === null ? (
          <p className="px-5 py-6 text-sm text-slate-500">Loading…</p>
        ) : docs.length === 0 ? (
          <p className="px-5 py-10 text-center text-sm text-slate-500">No documents yet. Upload your resume to get started.</p>
        ) : (
          <ul className="divide-y divide-slate-100">
            {docs.map((d) => (
              <li key={d.id} className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center">
                <div className="flex min-w-0 flex-1 items-center gap-3">
                  <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
                    <FileText className="size-4" aria-hidden />
                  </div>
                  <div className="min-w-0">
                    <p className="flex items-center gap-2 truncate text-sm font-medium text-slate-900">
                      <button type="button" onClick={() => rename(d)} className="truncate hover:underline" title="Rename">
                        {d.label ?? d.filename}
                      </button>
                      {d.is_default && (
                        <span className="inline-flex items-center gap-0.5 rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-700">
                          <Star className="size-3" aria-hidden /> Default
                        </span>
                      )}
                    </p>
                    <p className="truncate text-xs text-slate-500">
                      {KIND_LABELS[d.kind]} · {formatBytes(d.size_bytes)} · {new Date(d.created_at).toLocaleDateString()}
                      {d.label && <> · {d.filename}</>}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-1">
                  {d.extraction_status === "pending_review" && (
                    <button type="button" onClick={() => openReview(d.id)} className="inline-flex items-center gap-1 rounded-md bg-indigo-50 px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100">
                      <Sparkles className="size-3.5" aria-hidden /> Review suggestions
                    </button>
                  )}
                  {d.extraction_status === "reviewed" && d.kind === "resume" && d.parse_status === "parsed" && (
                    <button type="button" onClick={() => readAgain(d.id)} className="inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50" title="Read this resume again and review what it adds to your profile">
                      <Sparkles className="size-3.5" aria-hidden /> Fill profile from this
                    </button>
                  )}
                  <a href={`/api/documents/${d.id}/file`} target="_blank" rel="noopener noreferrer" className="rounded-md p-2 text-slate-500 hover:bg-slate-50 hover:text-slate-900" title="Open" aria-label={`Open ${d.filename}`}>
                    <ExternalLink className="size-4" aria-hidden />
                  </a>
                  {!d.is_default && (
                    <button type="button" onClick={() => setDefault(d.id)} className="rounded-md p-2 text-slate-500 hover:bg-slate-50 hover:text-slate-900" title={`Make default ${KIND_LABELS[d.kind].toLowerCase()}`} aria-label={`Make ${d.filename} the default`}>
                      <Star className="size-4" aria-hidden />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => { replaceTarget.current = d.id; replaceInput.current?.click(); }}
                    className="rounded-md p-2 text-slate-500 hover:bg-slate-50 hover:text-slate-900"
                    title="Replace file"
                    aria-label={`Replace ${d.filename}`}
                  >
                    <RefreshCw className="size-4" aria-hidden />
                  </button>
                  <button type="button" onClick={() => remove(d)} className="rounded-md p-2 text-slate-500 hover:bg-rose-50 hover:text-rose-600" title="Delete" aria-label={`Delete ${d.filename}`}>
                    <Trash2 className="size-4" aria-hidden />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
