/** Mirrors backend/app/services/{knowledge,answers}/schemas.py. */

export type KnowledgeFileSummary = {
  id: string;
  path: string;
  created_at: string;
  updated_at: string;
};

export type KnowledgeFile = KnowledgeFileSummary & { content: string };

export type ImportResult = { created: string[]; skipped: string[]; rejected: string[] };

export type SearchHit = {
  chunk_id: string;
  file_id: string;
  file_path: string;
  heading: string;
  snippet: string;
  score: number;
};

export type AnswerCategory =
  | "about_me"
  | "motivation"
  | "experience"
  | "behavioral"
  | "technical"
  | "logistics"
  | "other";

export const CATEGORY_LABELS: Record<AnswerCategory, string> = {
  about_me: "About me",
  motivation: "Motivation",
  experience: "Experience",
  behavioral: "Behavioral",
  technical: "Technical",
  logistics: "Logistics",
  other: "Other",
};

export type Answer = {
  id: string;
  question: string;
  category: AnswerCategory;
  company: string | null;
  answer: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type AnswerVersion = { version: number; answer: string; created_at: string };
export type AnswerDetail = Answer & { versions: AnswerVersion[] };
export type AnswerSuggestion = Answer & { score: number };

export const MAX_FILE_CHARS = 100_000;

/** "a/b/c.md" -> { folder: "a/b", name: "c" } */
export function splitPath(path: string): { folder: string; name: string } {
  const i = path.lastIndexOf("/");
  const file = i === -1 ? path : path.slice(i + 1);
  return { folder: i === -1 ? "" : path.slice(0, i), name: file.replace(/\.md$/i, "") };
}
