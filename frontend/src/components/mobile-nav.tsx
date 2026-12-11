"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { mainNav, navCurrent } from "@/lib/navigation";

/** Compact navigation for screens where the sidebar is hidden. */
export function MobileNav() {
  const pathname = usePathname();
  return (
    <nav aria-label="Main" className="flex flex-wrap gap-1 border-b border-slate-200 bg-white px-3 py-2 lg:hidden">
      {mainNav.map(({ href, label }) => {
        const current = navCurrent(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={current}
            className={`whitespace-nowrap rounded-md px-2.5 py-2 text-sm ${
              current ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-600"
            }`}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
