export const APPLICATION_STATUS = {
  draft: "Draft created",
  awaiting_answers: "Awaiting answers",
  ready_to_resume: "Ready to resume",
  needs_review: "Preview needs review",
  preview_ready: "Preview ready",
  preview_failed: "Preview failed",
  submitting: "Submitting",
  submitted: "Submitted",
  submit_failed: "Submission failed",
  needs_action: "Action needed",
  manual_only: "Apply on employer site",
} as const;

type ApplicationStatus = keyof typeof APPLICATION_STATUS;

export type Application = {
  id: string;
  job_id: string;
  title: string;
  company: string;
  status: ApplicationStatus;
  missing_fields: string[];
  resume_attached: boolean;
  updated_at: string;
  recruitment_status: string | null;
  submitted_at: string | null;
  submitted_by: "user" | "automation" | null;
  submission_target: string | null;
  confirmation_ref: string | null;
  status_detail?: string | null;
  application_url?: string | null;
};

export type ApplicationDetail = Application & {
  live_preview_ready?: boolean;
  form_summary?: { label: string; answer: string; source: string }[];
  events: { id: string; status: ApplicationStatus; created_at: string }[];
};

export const RECRUITMENT_STATUS: Record<string, string> = {
  applied: "Application confirmed by email",
  assessment: "Assessment requested",
  interview: "Interview stage",
  offer: "Offer received",
  rejected: "Not moving forward",
};
