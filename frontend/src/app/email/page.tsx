import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Email Connections" };

export default function Page() {
  return (
    <PlannedPage
      href="/email"
      plannedFeatures={[
        "Gmail through Google OAuth",
        "Outlook and Hotmail through Microsoft OAuth",
        "Your email password is never requested",
        "View and revoke granted permissions",
        "Toggle verification and recruitment tracking",
        "Test the connection",
      ]}
    />
  );
}
