import Link from "next/link";
import { ArrowRight, BriefcaseBusiness, MessageCircleQuestion, Search } from "lucide-react";
import { PageHeader } from "@/components/page-header";

const WORKSPACE_LINKS = [
  { href: "/jobs", label: "Explore jobs", detail: "Browse recent roles from the sources you follow.", icon: Search },
  { href: "/applications", label: "Track applications", detail: "Review drafts and see what you’ve submitted.", icon: BriefcaseBusiness },
  { href: "/clarifications", label: "Answer questions", detail: "Review drafts and fill in missing answers.", icon: MessageCircleQuestion },
];

export default function OverviewPage() {
  return (
    <>
      <PageHeader title="Overview" description="Find roles, review applications, and answer follow-up questions." />
      <ul className="grid gap-4 sm:grid-cols-3">
        {WORKSPACE_LINKS.map(({ href, label, detail, icon: Icon }) => (
          <li key={href}>
            <Link
              href={href}
              className="group flex h-full flex-col gap-3 rounded-xl border border-slate-200 bg-white p-5 hover:border-indigo-300"
            >
              <Icon className="size-5 text-indigo-600" aria-hidden />
              <div className="flex items-center justify-between gap-2 text-sm font-semibold text-slate-900">
                {label}
                <ArrowRight className="size-4 shrink-0 text-slate-400 group-hover:text-indigo-600" aria-hidden />
              </div>
              <p className="text-sm text-slate-600">{detail}</p>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
