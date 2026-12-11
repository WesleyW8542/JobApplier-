"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import type { Clarification } from "@/lib/clarifications";

export function ApplicationQuestionForm({ applicationId }: { applicationId: string }) {
  const router = useRouter();
  const [question, setQuestion] = useState("");
  const [sensitive, setSensitive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inbox = `/clarifications?application=${applicationId}`;

  async function addQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api<Clarification>(`/clarifications/by-application/${applicationId}`, {
        method: "POST",
        body: JSON.stringify({ question, sensitive }),
      });
      router.push(inbox);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t add the question.");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={addQuestion} className="space-y-3 border-t border-slate-200 pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor="application-question" className="font-medium text-slate-900">
          Add an application question
        </label>
        <Link href={inbox} className="text-sm font-medium text-indigo-700 hover:underline">
          View clarifications
        </Link>
      </div>
      <textarea
        id="application-question"
        className="block w-full rounded-lg border border-slate-300 p-2 text-sm"
        rows={2}
        value={question}
        minLength={3}
        maxLength={1000}
        required
        onChange={(event) => setQuestion(event.target.value)}
        placeholder="Why do you want to work here?"
      />
      <div className="flex flex-wrap items-center gap-3">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={sensitive}
            onChange={(event) => setSensitive(event.target.checked)}
          />
          Sensitive question · answer manually
        </label>
        <button
          type="submit"
          disabled={busy || question.trim().length < 3}
          className="rounded-lg border border-indigo-200 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
        >
          {busy ? "Adding…" : "Add question"}
        </button>
      </div>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </form>
  );
}
