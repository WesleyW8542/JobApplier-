import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Clarifications" };

export default function Page() {
  return (
    <PlannedPage
      href="/clarifications"
      plannedFeatures={[
        "Exact question, options and reason asked",
        "Suggested answers you can edit",
        "Save answers for future applications",
        "Mark answers as company-specific",
        "Similar questions grouped together",
        "Resume or skip the paused application",
      ]}
    />
  );
}
