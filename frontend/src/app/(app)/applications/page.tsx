import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Applications" };

export default function Page() {
  return (
    <PlannedPage
      href="/applications"
      plannedFeatures={[
        "Table and Kanban views",
        "Statuses from Discovered to Offer",
        "Generated answers and documents used",
        "Submission confirmations",
        "Per-application activity log",
        "Duplicate-submission protection",
      ]}
    />
  );
}
