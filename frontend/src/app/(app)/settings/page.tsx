import type { Metadata } from "next";
import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { SystemStatus } from "@/components/system-status";
import { settingsGroups } from "@/lib/navigation";

export const metadata: Metadata = { title: "Settings" };

export default function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Manage connections, automation, and application materials." />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        {settingsGroups.map(({ label, items }) => (
          <section key={label} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            <h2 className="border-b border-slate-200 px-5 py-4 text-sm font-semibold text-slate-900">{label}</h2>
            <ul className="divide-y divide-slate-100">
              {items.map(({ href, label, description, icon: Icon }) => (
                <li key={href}>
                  <Link href={href} className="flex items-center gap-3 px-5 py-3 hover:bg-slate-50">
                    <Icon className="size-4 shrink-0 text-indigo-600" aria-hidden />
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-slate-900">{label}</p>
                      <p className="text-sm text-slate-600">{description}</p>
                    </div>
                    <ChevronRight className="size-4 shrink-0 text-slate-400" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ))}
        <details className="rounded-xl border border-slate-200 bg-white p-4">
          <summary className="cursor-pointer px-1 text-sm font-semibold text-slate-900">System diagnostics</summary>
          <div className="mt-4"><SystemStatus /></div>
        </details>
      </div>
    </>
  );
}
