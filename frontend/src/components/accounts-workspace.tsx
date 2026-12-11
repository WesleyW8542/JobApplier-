"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Eye, LockKeyhole, Pencil, Plus, Trash2 } from "lucide-react";
import { CredentialTransferPanel } from "@/components/credential-transfer-panel";
import { inputClass } from "@/components/form";
import { PracticePortalPanel } from "@/components/practice-portal-panel";
import { useReauth } from "@/components/reauth-dialog";
import { api } from "@/lib/api";

const STATUS = {
  active: "Active",
  needs_verification: "Needs verification",
  needs_attention: "Needs attention",
  locked: "Locked",
};
type Account = { id: string; company: string; domain: string; status: keyof typeof STATUS };
type Credential = { username: string; password: string };
type Audit = { id: string; account_id: string; action: string; created_at: string };

const panel = "space-y-4 rounded-xl border border-slate-200 bg-white p-5";
const button = "inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-50 disabled:opacity-50";

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : "The vault request could not finish.";
}

export function AccountsWorkspace() {
  const { withReauth, dialog } = useReauth();
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [editing, setEditing] = useState<Account | "new" | null>(null);
  const [revealed, setRevealed] = useState<{ id: string; secret: Credential } | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function refresh() {
    const [rows, history] = await Promise.all([
      api<Account[]>("/credentials"), api<Audit[]>("/credentials/audit"),
    ]);
    setAccounts(rows);
    setAudit(history);
  }

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      api<Account[]>("/credentials", { signal: controller.signal }),
      api<Audit[]>("/credentials/audit", { signal: controller.signal }),
    ]).then(([rows, history]) => {
      setAccounts(rows);
      setAudit(history);
    }).catch((err) => {
      if (!controller.signal.aborted) setError(errorMessage(err));
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!revealed) return;
    const timeout = window.setTimeout(() => setRevealed(null), 30_000);
    return () => window.clearTimeout(timeout);
  }, [revealed]);

  async function mutate(action: () => Promise<void>) {
    setError("");
    setBusy(true);
    try {
      await action();
      await refresh();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const company = data.get("company");
    const password = data.get("password") || undefined;
    const isNew = editing === "new";
    const body = isNew
      ? { company, domain: data.get("domain"), username: data.get("username"), password }
      : { company, password, status: data.get("status") };
    const path = editing && editing !== "new" ? `/credentials/${editing.id}` : "/credentials";
    void mutate(async () => {
      await withReauth(() => api(path, { method: isNew ? "POST" : "PATCH", body: JSON.stringify(body) }));
      setEditing(null);
      setRevealed(null);
    });
  }

  function reveal(id: string) {
    if (revealed?.id === id) {
      setRevealed(null);
      return;
    }
    setRevealed(null);
    void mutate(async () => {
      const secret = await withReauth(() => api<Credential>(`/credentials/${id}/reveal`, { method: "POST" }));
      setRevealed({ id, secret });
    });
  }

  function remove(account: Account) {
    if (!window.confirm(`Remove the saved login for ${account.company} from your vault?`)) return;
    void mutate(async () => {
      await withReauth(() => api(`/credentials/${account.id}`, { method: "DELETE" }));
      setRevealed(null);
      setEditing(null);
    });
  }

  const filtered = accounts?.filter(({ company, domain }) =>
    `${company} ${domain}`.toLowerCase().includes(search.trim().toLowerCase()));
  const accountToEdit = editing === "new" ? null : editing;

  return (
    <div className="space-y-4">
      <section className={panel} aria-label="Saved career portal logins">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="text-sm text-slate-700">
            Search accounts
            <input className={inputClass} value={search} onChange={(e) => setSearch(e.target.value)} />
          </label>
          <button type="button" className={button} disabled={busy} onClick={() => setEditing("new")}>
            <Plus size={16} aria-hidden /> Add account
          </button>
        </div>
        {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
        {!accounts && !error && <p role="status">Loading accounts…</p>}
        {filtered?.length === 0 && <p className="text-sm text-slate-600">{search ? "No matching accounts." : "No career portal logins saved."}</p>}
        {editing && (
          <form onSubmit={save} className="space-y-3 rounded-lg bg-slate-50 p-4" key={accountToEdit?.id ?? "new"}>
            <h2 className="font-semibold text-slate-900">{accountToEdit ? "Edit account" : "Add a saved login"}</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-sm">Company<input name="company" className={inputClass} required maxLength={200} defaultValue={accountToEdit?.company} /></label>
              {!accountToEdit && (
                <>
                  <label className="text-sm">Login hostname<input name="domain" className={inputClass} required maxLength={253} placeholder="careers.example.com" /></label>
                  <label className="text-sm">Username<input name="username" className={inputClass} autoComplete="off" required maxLength={320} /></label>
                </>
              )}
              <label className="text-sm">
                {accountToEdit ? "New password (optional)" : "Password (optional)"}
                <input name="password" className={inputClass} type="password" autoComplete="new-password" maxLength={1024} />
              </label>
              {accountToEdit && (
                <label className="text-sm">
                  Status
                  <select name="status" className={inputClass} defaultValue={accountToEdit.status}>
                    {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                  </select>
                </label>
              )}
            </div>
            {!accountToEdit && <p className="text-sm text-slate-600">Leave the password empty to generate one.</p>}
            <div className="flex gap-2">
              <button className={button} disabled={busy}>Save account</button>
              <button className={button} disabled={busy} type="button" onClick={() => setEditing(null)}>Cancel</button>
            </div>
          </form>
        )}
        <ul className="divide-y divide-slate-200">
          {filtered?.map((account) => (
            <li key={account.id} className="space-y-3 py-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-medium text-slate-900">{account.company}</p>
                  <p className="text-sm text-slate-600">{account.domain} · {STATUS[account.status]}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className={button} disabled={busy} onClick={() => reveal(account.id)}>
                    <Eye size={16} aria-hidden /> {revealed?.id === account.id ? "Hide login" : "Reveal login"}
                  </button>
                  <button type="button" className={button} disabled={busy} onClick={() => setEditing(account)}>
                    <Pencil size={16} aria-hidden /> Edit
                  </button>
                  <button type="button" className={button} disabled={busy} onClick={() => remove(account)}>
                    <Trash2 size={16} aria-hidden /> Remove
                  </button>
                </div>
              </div>
              {revealed?.id === account.id && (
                <dl className="grid gap-1 break-all rounded-md bg-slate-50 p-3 text-sm">
                  <dt className="font-medium">Username</dt><dd className="font-mono">{revealed.secret.username}</dd>
                  <dt className="font-medium">Password</dt><dd className="font-mono">{revealed.secret.password}</dd>
                </dl>
              )}
            </li>
          ))}
        </ul>
      </section>
      <section className={panel} aria-labelledby="vault-activity">
        <h2 id="vault-activity" className="flex items-center gap-2 font-semibold"><LockKeyhole size={16} aria-hidden /> Vault activity</h2>
        {audit.length === 0 && <p className="text-sm text-slate-600">No vault activity yet.</p>}
        <ul className="space-y-2 text-sm text-slate-700">
          {audit.map((entry) => (
            <li key={entry.id} className="flex flex-wrap justify-between gap-2">
              <span className="capitalize">{entry.action.replaceAll("_", " ")} · {accounts?.find((item) => item.id === entry.account_id)?.company ?? "Removed account"}</span>
              <time dateTime={entry.created_at}>{new Date(entry.created_at).toLocaleString()}</time>
            </li>
          ))}
        </ul>
      </section>
      <CredentialTransferPanel withReauth={withReauth} onImported={() => mutate(async () => undefined)} />
      <PracticePortalPanel onUpdate={refresh} />
      {dialog}
    </div>
  );
}
