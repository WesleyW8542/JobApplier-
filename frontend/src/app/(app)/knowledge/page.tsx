import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "Knowledge Base" };

export default function Page() {
  return (
    <PlannedPage
      href="/knowledge"
      plannedFeatures={[
        "Markdown editor with folders",
        "Import an Obsidian vault",
        "Retrieves only the relevant notes per question",
        "Source references for every generated answer",
        "Reusable answer library",
        "Versioned confirmed answers",
      ]}
    />
  );
}
