import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Reports & Activity" };

export default function Page() {
  return (
    <PlannedPage
      href="/reports"
      plannedFeatures={[
        "Daily report history",
        "Application statistics",
        "AI usage and estimated cost",
        "Provider switches explained",
        "System errors",
        "Account and recruitment activity",
      ]}
    />
  );
}
