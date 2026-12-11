import type { Metadata } from "next";
import { AccountsWorkspace } from "@/components/accounts-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Accounts & Credentials" };

export default function Page() {
  return (
    <>
      <PageHeader title="Accounts & Credentials" description="Manage saved career portal logins and review vault activity." />
      <AccountsWorkspace />
    </>
  );
}
