import type { Metadata } from "next";
import Link from "next/link";
import { DeleteAccount } from "@/components/delete-account";
import { PageHeader } from "@/components/page-header";
import { ProfileEditor } from "@/components/profile/profile-editor";

export const metadata: Metadata = { title: "Candidate Profile" };

export default function ProfilePage() {
  return (
    <>
      <PageHeader
        title="Candidate Profile"
        description="Review the information JobApplier uses to fill applications."
        actions={<Link href="/documents" className="text-sm font-medium text-indigo-700 hover:underline">Upload a résumé</Link>}
      />
      <ProfileEditor />
      <DeleteAccount />
    </>
  );
}
