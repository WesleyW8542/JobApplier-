import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { ReportsWorkspace } from "@/components/reports-workspace";

export const metadata: Metadata = { title: "Reports & Activity" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Reports & Activity"
        description="Daily summaries of new matches, applications, questions waiting for you and AI usage."
      />
      <ReportsWorkspace />
    </>
  );
}
