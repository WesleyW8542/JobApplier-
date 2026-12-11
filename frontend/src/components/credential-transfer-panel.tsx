"use client";

import { useState, type FormEvent } from "react";
import { ArrowDownToLine, ArrowUpFromLine, ShieldAlert } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, apiBlob } from "@/lib/api";

type WithReauth = <T>(action: () => Promise<T>) => Promise<T>;
type Entry = {
  index: number;
  company: string;
  domain: string;
  username: string;
  status: "new" | "duplicate" | "invalid";
  reason: string | null;
};
type Preview = { format: string; entries: Entry[] };

const FORMAT_LABELS: Record<string, string> = {
  jobapplier_backup: "JobApplier encrypted backup",
  bitwarden_csv: "Bitwarden CSV",
  bitwarden_json: "Bitwarden JSON",
  "1password_1pux": "1Password (.1pux)",
  csv: "CSV",
};
const panel = "space-y-4 rounded-xl border border-slate-200 bg-white p-5";
const button =
  "inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50 disabled:opacity-50";

function save({ blob, filename }: { blob: Blob; filename: string }) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  // Revoke soon so the file's contents don't linger in memory.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const message = (e: unknown) => (e instanceof Error ? e.message : "The request couldn’t finish.");

export function CredentialTransferPanel({ withReauth, onImported }: { withReauth: WithReauth; onImported: () => void }) {
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; bad?: boolean } | null>(null);
  const [passphrase, setPassphrase] = useState("");
  const [confirm, setConfirm] = useState("");
  const [flavor, setFlavor] = useState<"bitwarden" | "generic">("bitwarden");
  const [ack, setAck] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [importPassphrase, setImportPassphrase] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setNotice(null);
    try {
      setNotice({ text: await action() });
    } catch (e) {
      setNotice({ text: message(e), bad: true });
    } finally {
      setBusy(false);
    }
  }

  function exportBackup(event: FormEvent) {
    event.preventDefault();
    if (passphrase !== confirm) {
      setNotice({ text: "The passphrases don’t match.", bad: true });
      return;
    }
    run(async () => {
      save(await withReauth(() => apiBlob("/credentials/export/backup", { method: "POST", body: JSON.stringify({ passphrase }) })));
      setPassphrase("");
      setConfirm("");
      return "Encrypted backup downloaded. Keep the passphrase somewhere safe: without it the backup can’t be opened.";
    });
  }

  function exportCsv() {
    run(async () => {
      save(
        await withReauth(() =>
          apiBlob("/credentials/export/csv", { method: "POST", body: JSON.stringify({ flavor, acknowledge_plaintext: true }) }),
        ),
      );
      setAck(false);
      return "CSV downloaded. Import it into your password manager, then delete the file.";
    });
  }

  const form = () => {
    const data = new FormData();
    if (file) data.append("file", file);
    if (importPassphrase) data.append("passphrase", importPassphrase);
    return data;
  };

  function loadPreview(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    run(async () => {
      const result = await withReauth(() => api<Preview>("/credentials/import/preview", { method: "POST", body: form() }));
      setPreview(result);
      setSelected(new Set(result.entries.filter((e) => e.status === "new").map((e) => e.index)));
      const fresh = result.entries.filter((e) => e.status === "new").length;
      return `${FORMAT_LABELS[result.format] ?? result.format}: ${fresh} new login${fresh === 1 ? "" : "s"} found. Choose which to import.`;
    });
  }

  function confirmImport() {
    run(async () => {
      const data = form();
      data.append("selected", [...selected].join(","));
      const result = await withReauth(() =>
        api<{ imported: number; skipped: number }>("/credentials/import", { method: "POST", body: data }),
      );
      setPreview(null);
      setFile(null);
      setImportPassphrase("");
      onImported();
      return `Imported ${result.imported} login${result.imported === 1 ? "" : "s"}. Delete the export file from your computer.`;
    });
  }

  const toggle = (index: number) =>
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });

  return (
    <section className={panel} aria-labelledby="vault-transfer">
      <h2 id="vault-transfer" className="font-semibold">
        Backup and transfer
      </h2>
      <p className="text-sm text-slate-600">
        Every export and import asks for your password again and appears in Vault activity. Exports leave your vault, so
        store them carefully.
      </p>

      <form onSubmit={exportBackup} className="space-y-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
          <ArrowDownToLine size={16} aria-hidden /> Encrypted backup
        </h3>
        <p className="text-xs text-slate-500">
          A file only this app can restore, encrypted with a passphrase you choose (at least 12 characters). We can’t
          recover a forgotten passphrase.
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input type="password" autoComplete="new-password" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} placeholder="Backup passphrase" aria-label="Backup passphrase" minLength={12} className={inputClass} />
          <input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} placeholder="Repeat passphrase" aria-label="Repeat backup passphrase" minLength={12} className={inputClass} />
          <button type="submit" disabled={busy || passphrase.length < 12} className={button}>
            Download backup
          </button>
        </div>
      </form>

      <div className="space-y-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
          <ShieldAlert size={16} aria-hidden /> Password-manager CSV
        </h3>
        <p className="text-xs text-amber-800">
          This file is <strong>not encrypted</strong>: anyone who gets it can read every password. Import it into your
          password manager straight away, then delete it. Don’t open it in a spreadsheet.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <select value={flavor} onChange={(e) => setFlavor(e.target.value as typeof flavor)} aria-label="CSV format" className="rounded-md border border-slate-300 px-2 py-1.5 text-sm">
            <option value="bitwarden">Bitwarden</option>
            <option value="generic">Generic (1Password, browsers)</option>
          </select>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} className="size-4" />I understand the file is unencrypted
          </label>
          <button type="button" onClick={exportCsv} disabled={busy || !ack} className={button}>
            Download CSV
          </button>
        </div>
      </div>

      <form onSubmit={loadPreview} className="space-y-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-800">
          <ArrowUpFromLine size={16} aria-hidden /> Import
        </h3>
        <p className="text-xs text-slate-500">
          A JobApplier backup, a Bitwarden .csv or unencrypted .json export, a 1Password .1pux or .csv export, or a browser
          CSV. You’ll see what would be imported first; nothing is kept from the file until you confirm.
        </p>
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            type="file"
            accept=".jabackup,.json,.csv,.1pux"
            aria-label="Export file"
            onChange={(e) => {
              setFile(e.target.files?.[0] ?? null);
              setPreview(null);
            }}
            className="text-sm"
          />
          <input type="password" autoComplete="off" value={importPassphrase} onChange={(e) => setImportPassphrase(e.target.value)} placeholder="Backup passphrase (JobApplier backups only)" aria-label="Backup passphrase for import" className={inputClass} />
          <button type="submit" disabled={busy || !file} className={button}>
            Preview
          </button>
        </div>
      </form>

      {preview && (
        <div className="space-y-2">
          <ul className="max-h-80 divide-y divide-slate-100 overflow-y-auto rounded-md border border-slate-200 text-sm">
            {preview.entries.map((e) => (
              <li key={e.index} className="flex items-center gap-3 px-3 py-2">
                <input
                  type="checkbox"
                  checked={selected.has(e.index)}
                  disabled={e.status !== "new"}
                  onChange={() => toggle(e.index)}
                  aria-label={`Import ${e.company}`}
                  className="size-4"
                />
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-medium text-slate-800">{e.company}</span>
                  {e.domain && <span className="text-slate-500"> · {e.domain} · {e.username}</span>}
                </span>
                <span className={`text-xs ${e.status === "new" ? "text-emerald-700" : e.status === "duplicate" ? "text-slate-500" : "text-rose-600"}`}>
                  {e.status === "new" ? "New" : e.reason}
                </span>
              </li>
            ))}
          </ul>
          <button type="button" onClick={confirmImport} disabled={busy || selected.size === 0} className={button}>
            Import {selected.size} selected
          </button>
        </div>
      )}

      {notice && (
        <p role="status" className={`text-sm ${notice.bad ? "text-rose-600" : "text-slate-700"}`}>
          {notice.text}
        </p>
      )}
    </section>
  );
}
