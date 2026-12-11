import type { Metadata } from "next";
import { KnowledgeWorkspace } from "@/components/knowledge/knowledge-workspace";
import { PageHeader } from "@/components/page-header";

export const metadata: Metadata = { title: "Knowledge Base" };

export default function KnowledgePage() {
  return (
    <>
      <PageHeader
        title="Knowledge Base"
        description="Markdown notes about your experience, projects and stories, plus answers you’ve confirmed. Applications only draw on what’s written here."
      />
      <KnowledgeWorkspace />
    </>
  );
}
