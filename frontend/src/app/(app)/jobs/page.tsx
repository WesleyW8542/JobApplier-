import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Job Discovery" };

export default function Page() {
  return (
    <PlannedPage
      href="/jobs"
      plannedFeatures={[
        "Listings from Greenhouse, Lever, Ashby and more",
        "Verified posting dates kept separate from discovery dates",
        "Filter by company, title and location",
        "Match score for every job",
        "Cross-source deduplication",
        "Submit a job URL manually",
      ]}
    />
  );
}
