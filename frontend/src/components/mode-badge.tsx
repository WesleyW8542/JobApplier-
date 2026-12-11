"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const LOOK: Record<string, { label: string; ring: string; dot: string }> = {
  dry_run: { label: "Dry run", ring: "bg-emerald-50 text-emerald-700 ring-emerald-200", dot: "bg-emerald-500" },
  review: { label: "Review", ring: "bg-sky-50 text-sky-700 ring-sky-200", dot: "bg-sky-500" },
  autonomous: { label: "Autonomous", ring: "bg-amber-50 text-amber-800 ring-amber-300", dot: "bg-amber-500" },
};

/** The signed-in user's effective operating mode. Pages fire `jobapplier:mode` after changing it. */
export function ModeBadge() {
  const [mode, setMode] = useState("dry_run");
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const load = () =>
      api<{ operating_mode: string; settings: { paused: boolean } }>("/automation/status", { signal: controller.signal })
        .then((s) => {
          setMode(s.operating_mode);
          setPaused(s.settings.paused);
        })
        .catch(() => undefined);
    void load();
    window.addEventListener("jobapplier:mode", load);
    return () => {
      controller.abort();
      window.removeEventListener("jobapplier:mode", load);
    };
  }, []);

  const look = LOOK[mode] ?? LOOK.dry_run;
  return (
    <Link
      href="/automation"
      title="Operating mode — change it on the Automation page"
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${look.ring}`}
    >
      <span className={`size-1.5 rounded-full ${look.dot}`} aria-hidden />
      {look.label}
      {paused && <span className="font-semibold">· paused</span>}
    </Link>
  );
}
