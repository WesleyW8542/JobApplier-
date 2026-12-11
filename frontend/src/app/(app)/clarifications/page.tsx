import type { Metadata } from "next";
import { Suspense } from "react";
import { ClarificationsWorkspace } from "@/components/clarifications-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Questions" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Questions"
        description="Review and approve answers before resuming an application."
      />
      <Suspense fallback={<p role="status">Loading questions…</p>}>
        <ClarificationsWorkspace />
      </Suspense>
    </>
  );
}
