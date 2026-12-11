import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Documents" };

export default function Page() {
  return (
    <PlannedPage
      href="/documents"
      plannedFeatures={[
        "Upload resumes, transcripts, cover letters",
        "Multiple resume versions",
        "Automatic parsing with PyMuPDF and python-docx",
        "Review and correct extracted data",
        "Preview, replace and delete",
        "File type and size validation",
      ]}
    />
  );
}
