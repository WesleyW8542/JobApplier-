import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { ReportsWorkspace } from "@/components/reports-workspace";

export const metadata: Metadata = { title: "Reports & Activity" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Reports & Activity"
        description="Scheduled summaries of applications, new matches, and questions waiting for you."
      />
      <ReportsWorkspace />
    </>
  );
}
