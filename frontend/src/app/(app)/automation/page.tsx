import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Automation" };

export default function Page() {
  return (
    <PlannedPage
      href="/automation"
      plannedFeatures={[
        "Dry run, Review and Autonomous modes",
        "Discovery and processing schedules",
        "Daily application limits",
        "Submission permissions",
        "Report delivery time and time zone",
        "Emergency pause",
      ]}
    />
  );
}
