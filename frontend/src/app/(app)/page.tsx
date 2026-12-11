import Link from "next/link";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { SystemStatus } from "@/components/system-status";

const METRICS = [
  { label: "Total applications", hint: "Tracked from Milestone 8" },
  { label: "Submitted today", hint: "Tracked from Milestone 8" },
  { label: "Jobs discovered today", hint: "Tracked from Milestone 6" },
  { label: "Pending clarifications", hint: "Tracked from Milestone 9" },
];

const NEXT_STEPS = [
  { href: "/profile", title: "Build your candidate profile", detail: "Your confirmed profile is the source of truth for every answer." },
  { href: "/documents", title: "Upload a resume", detail: "Parsed into structured data you review and correct." },
  { href: "/providers", title: "Connect an AI provider", detail: "Claude Code, Codex, or your own API key." },
];

export default function OverviewPage() {
  return (
    <>
      <PageHeader title="Overview" description="Automation status, activity and what needs your attention." />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {METRICS.map((m) => (
          <div key={m.label} className="rounded-xl border border-slate-200 bg-white p-5">
            <p className="text-sm text-slate-500">{m.label}</p>
            {/* An em dash, not 0: no data has been recorded yet. */}
            <p className="mt-2 text-3xl font-semibold tracking-tight text-slate-300">—</p>
            <p className="mt-1 text-xs text-slate-400">{m.hint}</p>
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <section className="rounded-xl border border-slate-200 bg-white">
            <h2 className="border-b border-slate-200 px-5 py-4 text-sm font-semibold text-slate-900">Get started</h2>
            <ul className="divide-y divide-slate-100">
              {NEXT_STEPS.map((s) => (
                <li key={s.href}>
                  <Link href={s.href} className="group flex items-center justify-between px-5 py-4 hover:bg-slate-50">
                    <div>
                      <p className="text-sm font-medium text-slate-900">{s.title}</p>
                      <p className="text-sm text-slate-500">{s.detail}</p>
                    </div>
                    <ArrowRight className="size-4 text-slate-400 transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        </div>

        <div className="space-y-6">
          <SystemStatus />
          <section className="rounded-xl border border-emerald-200 bg-emerald-50 p-5">
            <div className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
              <ShieldCheck className="size-4" aria-hidden />
              Submission safety
            </div>
            <p className="mt-1.5 text-sm text-emerald-700">
              Dry run (the default) never submits. Review submits only when you press Submit on a reviewed preview.
              Autonomous needs the server owner’s permission and your password. In this build, submissions only
              reach the local practice portal, never an employer.
            </p>
          </section>
        </div>
      </div>
    </>
  );
}
