"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { ConnectPanel } from "@/components/ai/connect-panel";
import { ProvidersManager } from "@/components/ai/providers-manager";

/** Simple setup first; API keys, local models, fallback and order under Advanced. */
export function AIProvidersPage() {
  const [version, setVersion] = useState(0);
  return (
    <div className="space-y-8">
      <ConnectPanel onChanged={() => setVersion((v) => v + 1)} />
      <details className="group rounded-xl border border-slate-200 bg-white">
        <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-4 text-sm font-medium text-slate-700">
          <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />
          Advanced: API keys, local models, fallback and order
        </summary>
        <div className="border-t border-slate-200 p-5">
          <ProvidersManager key={version} />
        </div>
      </details>
    </div>
  );
}
