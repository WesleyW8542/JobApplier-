/** Mirrors backend/app/services/discovery/schemas.py. */

export type SourceKind = "greenhouse" | "lever" | "ashby" | "simplify" | "jobright" | "radar";
export const INTERNSHIP_TRACKS = {
  all: "All internships",
  software: "Software engineering",
  data: "Data, AI and ML",
  product: "Product and design",
  hardware: "Hardware and engineering",
  security: "Security",
  quant: "Quant and trading",
} as const;
export type InternshipTrack = keyof typeof INTERNSHIP_TRACKS;

export type EmploymentType = "internship" | "full_time" | "part_time" | "contract" | "temporary";

export type JobSource = {
  id: string;
  kind: SourceKind;
  identifier: string;
  label: string | null;
  enabled: boolean;
  last_fetched_at: string | null;
  last_status: "ok" | "error" | null;
  last_error: string | null;
  job_count: number;
  created_at: string;
};

export type FetchResult = {
  source: JobSource;
  fetched: boolean;
  message: string;
  new_jobs: number;
  closed_jobs: number;
};

export type Job = {
  id: string;
  company: string;
  title: string;
  location: string | null;
  remote: boolean | null;
  employment_type: EmploymentType | null;
  application_url: string;
  posted_at: string | null;
  posted_date_confidence: "verified" | "inferred" | "unknown";
  deadline: string | null;
  salary_text: string | null;
  status: "open" | "closed";
  first_seen_at: string;
  closed_at: string | null;
  match: MatchSummary | null;
};

export type JobDetail = Job & {
  description: string;
  sources: { source: SourceKind; board: string; url: string; active: boolean }[];
};

export type JobPage = { items: Job[]; total: number };

export type Preferences = {
  keywords: string[];
  exclude_keywords: string[];
  locations: string[];
  remote_ok: boolean;
  employment_types: EmploymentType[];
  max_age_days: number;
  min_score: number;
  countries: string[];
  target_seasons: string[];
  interests: string[];
  internships_only: boolean;
  max_experience_years: number;
  apply_min_score: number;
  review_min_score: number;
  apply_within_days: number;
};

export const SOURCE_INFO: Record<SourceKind, { label: string; placeholder: string; help: string }> = {
  greenhouse: {
    label: "Greenhouse",
    placeholder: "https://job-boards.greenhouse.io/examplecorp",
    help: "A company's Greenhouse careers page, or just its board name.",
  },
  lever: {
    label: "Lever",
    placeholder: "https://jobs.lever.co/examplecorp",
    help: "A company's Lever careers page, or just its name.",
  },
  ashby: {
    label: "Ashby",
    placeholder: "https://jobs.ashbyhq.com/examplecorp",
    help: "A company's Ashby careers page, or just its name.",
  },
  simplify: {
    label: "Simplify internship list",
    placeholder: "Summer2027-Internships",
    help: "A public SimplifyJobs internship list on GitHub, e.g. Summer2027-Internships.",
  },
  radar: {
    label: "Internship Radar",
    placeholder: "https://github.com/IS-tib/internship-radar",
    help: "Internships sourced from employer boards in Internship Radar’s public GitHub feed.",
  },
  jobright: {
    label: "Jobright list",
    placeholder: "2026-Software-Engineer-Internship",
    help: "A public jobright-ai list on GitHub, e.g. 2026-Software-Engineer-Internship or 2026-Data-Analysis-Internship.",
  },
};

export const TYPE_LABELS: Record<EmploymentType, string> = {
  internship: "Internship",
  full_time: "Full-time",
  part_time: "Part-time",
  contract: "Contract",
  temporary: "Temporary",
};

const DAY = 86_400_000;

/** "Posted 3 days ago", honest about where the date came from. */
export function postedLabel(job: Pick<Job, "posted_at" | "posted_date_confidence">): string {
  if (!job.posted_at || job.posted_date_confidence === "unknown") return "Posting date unknown";
  const days = Math.floor((Date.now() - new Date(job.posted_at).getTime()) / DAY);
  const when = days <= 0 ? "today" : days === 1 ? "yesterday" : `${days} days ago`;
  return job.posted_date_confidence === "verified" ? `Posted ${when}` : `Source date: ${when} (unverified)`;
}

/** Only http(s) links are rendered, whatever a job board returns. */
export function safeUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}

export type MatchSummary = {
  score: number;
  rules_score: number;
  ai_score: number | null;
  eligibility_status: "eligible" | "needs_review" | "ineligible";
  state: "new" | "saved" | "dismissed";
  ai_stale: boolean;
  relevance_score: number | null;
  relevance: "relevant" | "review" | "not_relevant" | null;
};

export type MatchDetail = MatchSummary & {
  job_id: string;
  eligibility: { check: string; result: "pass" | "review" | "fail"; detail: string; excerpt?: string | null }[];
  relevance_reason: string | null;
  relevance_by: "rules" | "ai" | null;
  description_status: "fetched" | "unavailable" | "closed" | "retry" | null;
  rules_detail: {
    components: Record<"skills" | "role" | "location" | "type", { points: number; max: number }>;
    matched_skills: string[];
    missing_skills: string[];
    title_keywords: string[];
    location_note: string;
    limited_evidence: boolean;
  };
  ai_explanation: {
    summary: string;
    strengths: { point: string; evidence: string[] }[];
    gaps: string[];
    recommendation: "strong_match" | "good_match" | "possible_match" | "weak_match";
    dropped_unsupported: number;
    facts: Record<string, string>;
  } | null;
  ai_provider: string | null;
  ai_model: string | null;
  ai_scored_at: string | null;
};

export const ELIGIBILITY_LABELS: Record<MatchSummary["eligibility_status"], { label: string; tone: string }> = {
  eligible: { label: "No blockers found", tone: "bg-emerald-50 text-emerald-700" },
  needs_review: { label: "Check requirements", tone: "bg-amber-50 text-amber-700" },
  ineligible: { label: "Not eligible", tone: "bg-rose-50 text-rose-700" },
};

export const RECOMMENDATION_LABELS: Record<NonNullable<MatchDetail["ai_explanation"]>["recommendation"], string> = {
  strong_match: "Strong match",
  good_match: "Good match",
  possible_match: "Possible match",
  weak_match: "Weak match",
};

export function scoreTone(score: number): string {
  if (score >= 75) return "bg-emerald-600 text-white";
  if (score >= 50) return "bg-indigo-600 text-white";
  if (score >= 30) return "bg-slate-400 text-white";
  return "bg-slate-200 text-slate-600";
}
