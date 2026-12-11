import type { Metadata } from "next";
import { Suspense } from "react";
import { ApplicationsWorkspace } from "@/components/applications-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Applications" };

export default function ApplicationsPage() {
  return (
    <>
      <PageHeader
        title="Applications"
        description="Review your local dry runs and application history."
      />
      <Suspense fallback={<p role="status">Loading applications…</p>}>
        <ApplicationsWorkspace />
      </Suspense>
    </>
  );
}
