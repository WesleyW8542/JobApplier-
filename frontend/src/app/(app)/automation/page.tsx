import type { Metadata } from "next";
import { AutomationWorkspace } from "@/components/automation-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Automation" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Automation"
        description="Turn on auto-apply and watch your applications."
      />
      <AutomationWorkspace />
    </>
  );
}
