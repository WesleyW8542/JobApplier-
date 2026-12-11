/** Mirrors backend/app/services/profile/schemas.py. */

export type WorkAuthorization = "citizen_or_permanent_resident" | "visa_holder" | "not_authorized";

export type Education = {
  school: string;
  degree: string | null;
  field_of_study: string | null;
  start_date: string | null;
  end_date: string | null;
  gpa: string | null;
};

export type Experience = {
  company: string;
  title: string;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  description: string | null;
};

export type Project = {
  name: string;
  url: string | null;
  technologies: string[];
  description: string | null;
};

export type Profile = {
  full_name: string | null;
  email: string | null;
  phone: string | null;
  location: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  website_url: string | null;
  work_authorization: WorkAuthorization | null;
  requires_sponsorship: boolean | null;
  skills: string[];
  certifications: string[];
  languages: string[];
  preferred_locations: string[];
  employment_types: string[];
  salary_expectation: string | null;
  min_hourly_pay: number | null;
  availability: string | null;
  education: Education[];
  experiences: Experience[];
  projects: Project[];
};

export const emptyEducation = (): Education => ({
  school: "", degree: null, field_of_study: null, start_date: null, end_date: null, gpa: null,
});
export const emptyExperience = (): Experience => ({
  company: "", title: "", location: null, start_date: null, end_date: null, description: null,
});
export const emptyProject = (): Project => ({ name: "", url: null, technologies: [], description: null });

export const WORK_AUTH_LABELS: Record<WorkAuthorization, string> = {
  citizen_or_permanent_resident: "Citizen or permanent resident",
  visa_holder: "Authorized on a visa",
  not_authorized: "Not currently authorized",
};

export const EMPLOYMENT_TYPES = ["internship", "full-time", "part-time", "contract", "co-op"];
