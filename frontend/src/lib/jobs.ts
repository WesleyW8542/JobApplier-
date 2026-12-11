/** Mirrors backend/app/services/discovery/schemas.py. */

export type SourceKind = "greenhouse" | "lever" | "ashby" | "simplify";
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
    label: "Internship list (GitHub)",
    placeholder: "Summer2027-Internships",
    help: "A public SimplifyJobs internship list on GitHub, e.g. Summer2027-Internships.",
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
  return job.posted_date_confidence === "verified" ? `Posted ${when}` : `Posted about ${when} (estimated)`;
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
