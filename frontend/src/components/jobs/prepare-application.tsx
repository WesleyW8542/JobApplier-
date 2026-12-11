"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { api } from "@/lib/api";
import type { ApplicationDetail } from "@/lib/applications";

export function PrepareApplication({ jobId }: { jobId: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function prepare() {
    setBusy(true);
    setError("");
    try {
      const application = await api<ApplicationDetail>(`/applications/by-job/${jobId}`, { method: "POST" });
      router.push(`/applications?id=${application.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn’t prepare the application.");
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <button
        type="button"
        onClick={prepare}
        disabled={busy}
        className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
      >
        {busy ? "Preparing…" : "Prepare application"}
      </button>
      {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    </div>
  );
}
