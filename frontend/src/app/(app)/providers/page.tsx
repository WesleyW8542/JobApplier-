import type { Metadata } from "next";
import { ProvidersManager } from "@/components/ai/providers-manager";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "AI Providers" };

export default function ProvidersPage() {
  return (
    <>
      <PageHeader
        title="AI Providers"
        description="Choose which AI does the work, in what order, and what happens when one is unavailable. AI never sees your passwords or keys."
      />
      <ProvidersManager />
    </>
  );
}
