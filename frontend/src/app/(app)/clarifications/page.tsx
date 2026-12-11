import type { Metadata } from "next";
import { Suspense } from "react";
import { ClarificationsWorkspace } from "@/components/clarifications-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Clarifications" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Clarifications"
        description="Review application questions, approve answers, and resume your local dry runs."
      />
      <Suspense fallback={<p role="status">Loading clarifications…</p>}>
        <ClarificationsWorkspace />
      </Suspense>
    </>
  );
}
