import type { Metadata } from "next";
import { JobsWorkspace } from "@/components/jobs/jobs-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Job Discovery" };

export default function JobsPage() {
  return (
    <>
      <PageHeader
        title="Job Discovery"
        description="Recent postings from the public job boards you follow, deduplicated, with honest posting dates."
      />
      <JobsWorkspace />
    </>
  );
}
