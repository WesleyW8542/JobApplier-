/** Mirrors backend/app/services/documents/{schemas,extraction}.py. */

export type DocumentKind = "resume" | "transcript" | "cover_letter" | "other";

export const KIND_LABELS: Record<DocumentKind, string> = {
  resume: "Resume",
  transcript: "Transcript",
  cover_letter: "Cover letter",
  other: "Other",
};

export type DocumentSummary = {
  id: string;
  kind: DocumentKind;
  label: string | null;
  is_default: boolean;
  filename: string;
  content_type: string;
  size_bytes: number;
  parse_status: string;
  parse_error: string | null;
  extraction_status: "none" | "pending_review" | "reviewed";
  created_at: string;
  updated_at: string;
};

export type Suggestion = { value: string; source: string };

export type EducationSuggestion = {
  school: string;
  degree: string | null;
  field_of_study: string | null;
  end_date: string | null;
  gpa: string | null;
  source: string;
};

export type ExperienceSuggestion = {
  company: string;
  title: string;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  description: string | null;
  source: string;
};

export type ProjectSuggestion = {
  name: string;
  url: string | null;
  technologies: string[];
  description: string | null;
  source: string;
};

export type Extraction = {
  full_name: Suggestion | null;
  email: Suggestion | null;
  phone: Suggestion | null;
  linkedin_url: Suggestion | null;
  github_url: Suggestion | null;
  website_url: Suggestion | null;
  // Missing in extractions stored before these fields existed.
  location?: Suggestion | null;
  skills: string[];
  education: EducationSuggestion[];
  experiences?: ExperienceSuggestion[];
  projects?: ProjectSuggestion[];
  gpa: Suggestion | null;
  warnings: string[];
};

export type DocumentDetail = DocumentSummary & {
  extraction: Extraction | null;
  text_preview: string | null;
};

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
