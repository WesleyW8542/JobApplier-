import type { Metadata } from "next";
import { Suspense } from "react";
import { EmailConnections } from "@/components/email-connections";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Email Connections" };

export default function Page() {
  return (
    <>
      <PageHeader title="Email Connections" description="Connect a Gmail mailbox with read-only access." />
      <Suspense fallback={<p role="status">Loading email connections…</p>}>
        <EmailConnections />
      </Suspense>
    </>
  );
}
