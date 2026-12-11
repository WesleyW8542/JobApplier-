import type { Metadata } from "next";
import { DocumentsManager } from "@/components/documents/documents-manager";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Documents" };

export default function DocumentsPage() {
  return (
    <>
      <PageHeader
        title="Documents"
        description="Resumes, transcripts and cover letters. Uploads are read automatically, and you approve what goes into your profile."
      />
      <DocumentsManager />
    </>
  );
}
