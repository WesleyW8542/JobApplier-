import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Candidate Profile" };

export default function Page() {
  return (
    <PlannedPage
      href="/profile"
      plannedFeatures={[
        "Contact details and links",
        "Education, experience and projects",
        "Skills, certifications, languages",
        "Work authorization you confirm yourself",
        "Job targets and preferences",
        "Every field editable, nothing assumed",
      ]}
    />
  );
}
