"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { allNavItems } from "@/lib/navigation";

/** Horizontal scrolling nav for small screens, where the sidebar is hidden. */
export function MobileNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex gap-1 overflow-x-auto border-b border-slate-200 bg-white px-3 py-2 lg:hidden">
      {allNavItems.map(({ href, label }) => {
        const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={`whitespace-nowrap rounded-md px-3 py-1.5 text-sm ${
              active ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600"
            }`}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
