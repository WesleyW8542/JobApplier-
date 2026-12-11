import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Accounts & Credentials" };

export default function Page() {
  return (
    <PlannedPage
      href="/accounts"
      plannedFeatures={[
        "Encrypted vault for career portal logins",
        "Strong unique generated passwords",
        "Passwords masked; reveal needs re-authentication",
        "Search and filter by company or platform",
        "Encrypted backup and CSV export",
        "Audit log of sensitive actions",
      ]}
    />
  );
}
