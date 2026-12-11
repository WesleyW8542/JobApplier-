import type { Metadata } from "next";
import { JobsWorkspace } from "@/components/jobs/jobs-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Jobs" };

export default function JobsPage() {
  return (
    <>
      <PageHeader
        title="Jobs"
        description="Browse and filter recent postings from the sources you follow."
      />
      <JobsWorkspace />
    </>
  );
}
