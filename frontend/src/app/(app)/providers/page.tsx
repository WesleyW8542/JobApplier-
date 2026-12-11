import type { Metadata } from "next";
import { AIProvidersPage } from "@/components/ai/ai-providers-page";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "AI Providers" };

export default function ProvidersPage() {
  return (
    <>
      <PageHeader
        title="AI Providers"
        description="Log in with Claude or ChatGPT and choose how much AI the app may use. You sign in on their own pages; JobApplier never sees your password."
      />
      <AIProvidersPage />
    </>
  );
}
