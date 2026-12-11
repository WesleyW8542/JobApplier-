import type { Metadata } from "next";
import { PageHeader } from "@/components/page-header";
import { ProfileEditor } from "@/components/profile/profile-editor";

export const metadata: Metadata = { title: "Candidate Profile" };

export default function ProfilePage() {
  return (
    <>
      <PageHeader
        title="Candidate Profile"
        description="Your confirmed profile is the source of truth for every application. Nothing here is guessed."
      />
      <ProfileEditor />
    </>
  );
}
