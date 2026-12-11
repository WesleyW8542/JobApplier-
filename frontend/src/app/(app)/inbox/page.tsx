import type { Metadata } from "next";
import { Suspense } from "react";
import { PageHeader } from "@/components/page-header";
import { RecruitmentInbox } from "@/components/recruitment-inbox";

export const metadata: Metadata = { title: "Recruitment Inbox" };

export default function Page() {
  return (
    <>
      <PageHeader
        title="Recruitment Inbox"
        description="Confirmations, assessments, interviews and offers from your connected mailboxes, with deadlines first."
      />
      <Suspense fallback={<p role="status">Loading inbox…</p>}>
        <RecruitmentInbox />
      </Suspense>
    </>
  );
}
