import type { Metadata } from "next";
import { AutomationWorkspace } from "@/components/automation-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Automation" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Automation"
        description="Schedule discovery, matching and draft preparation in the background, with an emergency pause."
      />
      <AutomationWorkspace />
    </>
  );
}
