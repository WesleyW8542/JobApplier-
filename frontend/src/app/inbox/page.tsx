import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Recruitment Inbox" };

export default function Page() {
  return (
    <PlannedPage
      href="/inbox"
      plannedFeatures={[
        "Confirmations, assessments, interviews, offers",
        "Time-sensitive messages first",
        "Deadlines and required actions extracted",
        "Messages linked to applications",
        "Mark messages as reviewed",
        "Only recruitment mail, never your whole inbox",
      ]}
    />
  );
}
