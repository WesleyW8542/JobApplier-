export const CLARIFICATION_REASON = {
  review: "Waiting for an answer.",
  sensitive: "This question needs your own answer.",
  credential: "Skip this question to keep passwords and verification codes out of the preview.",
  insufficient_evidence: "There was too little relevant evidence to draft an answer.",
  provider_setup: "Set up an AI provider to draft an answer.",
  provider_unavailable: "The AI provider could not finish. Try again or write your own answer.",
  grounded: "Drafted using the passages below. Review the wording before approving.",
  drafted_for_review: "Review the draft against its sources before approving.",
  salary: "Drafted from this role's posted pay and your minimum. Review before approving.",
} as const;

export type Clarification = {
  id: string;
  application_id: string;
  company: string;
  title: string;
  question: string;
  sensitive: boolean;
  status: "pending" | "approved" | "skipped";
  reason: keyof typeof CLARIFICATION_REASON;
  suggestion: string | null;
  citations: { label: string; quote: string }[];
  approved_answer: string | null;
  answer_id: string | null;
};
