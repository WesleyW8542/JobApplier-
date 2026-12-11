import type { Metadata } from "next";
import { PlannedPage } from "@/components/planned-page";

export const metadata: Metadata = { title: "AI Providers" };

export default function Page() {
  return (
    <PlannedPage
      href="/providers"
      plannedFeatures={[
        "Claude Code and Codex through official sign-in",
        "OpenAI, Anthropic and Gemini API keys",
        "Primary and authorized fallback provider",
        "Daily and monthly spending caps",
        "Honest connection and usage status",
        "Never moves you to paid API usage without consent",
      ]}
    />
  );
}
