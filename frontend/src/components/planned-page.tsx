import { findNavItem } from "@/lib/navigation";
import { PageHeader } from "@/components/page-header";

/**
 * Placeholder for a page whose feature lands in a later milestone.
 * It states plainly what is coming instead of showing fake data.
 */
export function PlannedPage({ href, plannedFeatures }: { href: string; plannedFeatures: string[] }) {
  const { label, description, icon: Icon, milestone } = findNavItem(href);

  return (
    <>
      <PageHeader title={label} description={description} />
      <section className="rounded-xl border border-dashed border-slate-300 bg-white px-6 py-12 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
          <Icon className="size-6" aria-hidden />
        </div>
        <h2 className="mt-4 text-base font-semibold text-slate-900">Not built yet</h2>
        <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
          This page becomes functional in Milestone {milestone}. Here is what it will do:
        </p>
        <ul className="mx-auto mt-6 grid max-w-xl gap-2 text-left text-sm text-slate-600 sm:grid-cols-2">
          {plannedFeatures.map((f) => (
            <li key={f} className="flex items-start gap-2 rounded-md bg-slate-50 px-3 py-2">
              <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-indigo-400" aria-hidden />
              {f}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
