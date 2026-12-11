"use client";

import { useEffect, useState } from "react";
import { Check, ChevronDown, Info, X } from "lucide-react";
import { inputClass } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import type { DocumentDetail, EducationSuggestion, ExperienceSuggestion, ProjectSuggestion } from "@/lib/documents";
import type { Profile } from "@/lib/profile";

const CONTACT_FIELDS = [
  ["full_name", "Full name"],
  ["email", "Email"],
  ["phone", "Phone"],
  ["linkedin_url", "LinkedIn"],
  ["github_url", "GitHub"],
  ["website_url", "Website"],
  ["location", "Location"],
] as const;
type ContactKey = (typeof CONTACT_FIELDS)[number][0];

type Choice = { use: boolean; value: string };
type ExperienceChoice = ExperienceSuggestion & { use: boolean };
type ProjectChoice = Omit<ProjectSuggestion, "technologies"> & { technologies: string; use: boolean };

const sameJob = (a: { company: string; title: string }, b: { company: string; title: string }) =>
  a.company.toLowerCase() === b.company.toLowerCase() && a.title.toLowerCase() === b.title.toLowerCase();

/**
 * Lets the user approve, edit or skip each suggestion. Nothing is written to the
 * profile until they press "Add to profile".
 */
export function ExtractionReview({
  doc,
  onDone,
  onClose,
}: {
  doc: DocumentDetail;
  onDone: () => void;
  onClose: () => void;
}) {
  const ex = doc.extraction;
  const [profile, setProfile] = useState<Profile | null>(null);
  const [contact, setContact] = useState<Partial<Record<ContactKey, Choice>>>({});
  const [skills, setSkills] = useState<Record<string, boolean>>({});
  const [education, setEducation] = useState<(EducationSuggestion & { use: boolean })[]>([]);
  const [experiences, setExperiences] = useState<ExperienceChoice[]>([]);
  const [projects, setProjects] = useState<ProjectChoice[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api<Profile>("/profile").then((p) => {
      setProfile(p);
      if (!ex) return;
      // Pre-select a suggestion only when the profile field is still empty.
      const c: Partial<Record<ContactKey, Choice>> = {};
      for (const [key] of CONTACT_FIELDS) {
        const s = ex[key];
        if (s) c[key] = { use: !p[key], value: s.value };
      }
      setContact(c);
      const known = new Set(p.skills.map((s) => s.toLowerCase()));
      setSkills(Object.fromEntries(ex.skills.filter((s) => !known.has(s.toLowerCase())).map((s) => [s, true])));
      // A transcript's GPA belongs to its school's education entry.
      const edu = ex.education.map((e, i) => ({
        ...e,
        gpa: e.gpa ?? (i === 0 && ex.gpa ? ex.gpa.value : null),
        use: true,
      }));
      setEducation(edu);
      // Entries missing a company or title can't be saved until the user fills them in.
      setExperiences(
        (ex.experiences ?? []).map((e) => ({
          ...e,
          use: Boolean(e.company && e.title) && !p.experiences.some((x) => sameJob(x, e)),
        })),
      );
      setProjects(
        (ex.projects ?? []).map((pr) => ({
          ...pr,
          technologies: pr.technologies.join(", "),
          use: !p.projects.some((x) => x.name.toLowerCase() === pr.name.toLowerCase()),
        })),
      );
    }).catch((e) => setError(e instanceof Error ? e.message : "Couldn’t load your profile."));
  }, [ex]);

  if (!ex) return null;
  const nothingFound =
    CONTACT_FIELDS.every(([k]) => !ex[k]) &&
    ex.skills.length === 0 &&
    ex.education.length === 0 &&
    !ex.experiences?.length &&
    !ex.projects?.length &&
    !ex.gpa;

  async function apply() {
    setSaving(true);
    setError(null);
    const body: Record<string, unknown> = {
      skills: Object.entries(skills).filter(([, on]) => on).map(([s]) => s),
      education: education
        .filter((e) => e.use)
        .map((e) => ({ school: e.school, degree: e.degree, field_of_study: e.field_of_study, end_date: e.end_date, gpa: e.gpa })),
      experiences: experiences
        .filter((e) => e.use)
        .map((e) => ({
          company: e.company,
          title: e.title,
          location: e.location,
          start_date: e.start_date,
          end_date: e.end_date,
          description: e.description,
        })),
      projects: projects
        .filter((pr) => pr.use)
        .map((pr) => ({
          name: pr.name,
          url: pr.url,
          technologies: pr.technologies.split(",").map((t) => t.trim()).filter(Boolean),
          description: pr.description,
        })),
    };
    const incomplete = experiences.find((e) => e.use && !(e.company.trim() && e.title.trim()));
    if (incomplete) {
      setSaving(false);
      setError("Each work experience you add needs a company and a title.");
      return;
    }
    for (const [key] of CONTACT_FIELDS) {
      const c = contact[key];
      if (c?.use && c.value.trim()) body[key] = c.value.trim();
    }
    try {
      await api(`/documents/${doc.id}/apply`, { method: "POST", body: JSON.stringify(body) });
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? Object.values(e.fieldErrors)[0] ?? e.message : "Couldn’t apply changes.");
    } finally {
      setSaving(false);
    }
  }

  async function dismiss() {
    await api(`/documents/${doc.id}/dismiss`, { method: "POST" }).catch(() => undefined);
    onDone();
  }

  return (
    <section className="rounded-xl border border-indigo-200 bg-white shadow-sm" aria-labelledby="review-title">
      <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 id="review-title" className="text-sm font-semibold text-slate-900">
            Review what we found in {doc.label ?? doc.filename}
          </h2>
          <p className="mt-0.5 text-sm text-slate-500">
            Check each suggestion and fix anything that’s wrong. Only ticked items are added to your profile.
          </p>
        </div>
        <button type="button" onClick={onClose} className="rounded-md p-1.5 text-slate-400 hover:bg-slate-50 hover:text-slate-700" aria-label="Close review">
          <X className="size-4" aria-hidden />
        </button>
      </div>

      <div className="space-y-6 p-5">
        {ex.warnings.map((w) => (
          <p key={w} className="flex gap-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-800">
            <Info className="mt-0.5 size-4 shrink-0" aria-hidden />
            {w}
          </p>
        ))}
        {nothingFound && !ex.warnings.length && (
          <p className="text-sm text-slate-500">We didn’t find anything to suggest in this document.</p>
        )}
        {!profile && !error && <p className="text-sm text-slate-500">Loading…</p>}

        {profile && CONTACT_FIELDS.some(([k]) => contact[k]) && (
          <fieldset>
            <legend className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">Contact</legend>
            <div className="space-y-3">
              {CONTACT_FIELDS.map(([key, label]) => {
                const c = contact[key];
                if (!c) return null;
                const current = profile[key];
                return (
                  <div key={key} className="grid items-start gap-2 sm:grid-cols-[10rem_1fr]">
                    <label className="flex items-center gap-2 pt-2 text-sm font-medium text-slate-700">
                      <input
                        type="checkbox"
                        checked={c.use}
                        onChange={(e) => setContact({ ...contact, [key]: { ...c, use: e.target.checked } })}
                        className="size-4 rounded border-slate-300 text-indigo-600"
                      />
                      {label}
                    </label>
                    <div>
                      <input
                        aria-label={label}
                        value={c.value}
                        onChange={(e) => setContact({ ...contact, [key]: { use: true, value: e.target.value } })}
                        className={inputClass}
                      />
                      <p className="mt-1 text-xs text-slate-500">
                        {current ? <>Currently <span className="font-medium">{current}</span>. Ticking replaces it.</> : "Not set in your profile yet."}
                      </p>
                      <Source text={ex[key]!.source} />
                    </div>
                  </div>
                );
              })}
            </div>
          </fieldset>
        )}

        {profile && ex.skills.length > 0 && (
          <fieldset>
            <legend className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">Skills</legend>
            <div className="flex flex-wrap gap-2">
              {ex.skills.map((s) => {
                const already = !(s in skills);
                const on = skills[s];
                return (
                  <button
                    key={s}
                    type="button"
                    disabled={already}
                    aria-pressed={already ? undefined : on}
                    onClick={() => setSkills({ ...skills, [s]: !on })}
                    className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-sm ring-1 ring-inset ${
                      already
                        ? "cursor-default text-slate-400 ring-slate-200"
                        : on
                          ? "bg-indigo-50 text-indigo-700 ring-indigo-200"
                          : "text-slate-500 ring-slate-300 hover:bg-slate-50"
                    }`}
                    title={already ? "Already in your profile" : undefined}
                  >
                    {(already || on) && <Check className="size-3.5" aria-hidden />}
                    {s}
                  </button>
                );
              })}
            </div>
            <p className="mt-2 text-xs text-slate-500">Matched from a list of known technologies. Click to toggle. Greyed-out skills are already in your profile.</p>
          </fieldset>
        )}

        {profile && education.length > 0 && (
          <fieldset>
            <legend className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">Education</legend>
            <div className="space-y-3">
              {education.map((e, i) => {
                const set = (patch: Partial<EducationSuggestion & { use: boolean }>) =>
                  setEducation(education.map((x, j) => (j === i ? { ...x, ...patch } : x)));
                const exists = profile.education.some((p) => p.school.toLowerCase() === e.school.toLowerCase());
                return (
                  <div key={i} className={`rounded-lg border p-4 ${e.use ? "border-slate-200" : "border-dashed border-slate-200 opacity-60"}`}>
                    <label className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-700">
                      <input type="checkbox" checked={e.use} onChange={(ev) => set({ use: ev.target.checked })} className="size-4 rounded border-slate-300 text-indigo-600" />
                      {exists ? "Fill in missing details for this school" : "Add this school"}
                    </label>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <MiniField label="School" value={e.school} onChange={(v) => set({ school: v ?? "" })} />
                      <MiniField label="Degree" value={e.degree} onChange={(v) => set({ degree: v })} />
                      <MiniField label="Field of study" value={e.field_of_study} onChange={(v) => set({ field_of_study: v })} />
                      <MiniField label="End / expected (YYYY-MM)" value={e.end_date} onChange={(v) => set({ end_date: v })} />
                      <MiniField label="GPA" value={e.gpa} onChange={(v) => set({ gpa: v })} />
                    </div>
                    <Source text={e.source} />
                  </div>
                );
              })}
            </div>
          </fieldset>
        )}

        {profile && experiences.length > 0 && (
          <fieldset>
            <legend className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">Work experience</legend>
            <div className="space-y-3">
              {experiences.map((e, i) => {
                const set = (patch: Partial<ExperienceChoice>) =>
                  setExperiences(experiences.map((x, j) => (j === i ? { ...x, ...patch } : x)));
                const exists = profile.experiences.some((x) => sameJob(x, e));
                return (
                  <div key={i} className={`rounded-lg border p-4 ${e.use ? "border-slate-200" : "border-dashed border-slate-200 opacity-60"}`}>
                    <label className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-700">
                      <input type="checkbox" checked={e.use} onChange={(ev) => set({ use: ev.target.checked })} className="size-4 rounded border-slate-300 text-indigo-600" />
                      {exists ? "Fill in missing details for this role" : "Add this role"}
                    </label>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <MiniField label="Company" value={e.company} onChange={(v) => set({ company: v ?? "" })} />
                      <MiniField label="Title" value={e.title} onChange={(v) => set({ title: v ?? "" })} />
                      <MiniField label="Location" value={e.location} onChange={(v) => set({ location: v })} />
                      <div className="grid grid-cols-2 gap-3">
                        <MiniField label="Start (YYYY-MM)" value={e.start_date} onChange={(v) => set({ start_date: v })} />
                        <MiniField label="End (YYYY-MM)" value={e.end_date} onChange={(v) => set({ end_date: v })} />
                      </div>
                      <MiniArea label="Description" value={e.description} onChange={(v) => set({ description: v })} />
                    </div>
                    <Source text={e.source} />
                  </div>
                );
              })}
            </div>
            <p className="mt-2 text-xs text-slate-500">Read from your resume’s layout. Check the company and title, and leave the end date empty for a current role.</p>
          </fieldset>
        )}

        {profile && projects.length > 0 && (
          <fieldset>
            <legend className="mb-2 text-xs font-medium uppercase tracking-wider text-slate-400">Projects</legend>
            <div className="space-y-3">
              {projects.map((pr, i) => {
                const set = (patch: Partial<ProjectChoice>) =>
                  setProjects(projects.map((x, j) => (j === i ? { ...x, ...patch } : x)));
                const exists = profile.projects.some((x) => x.name.toLowerCase() === pr.name.toLowerCase());
                return (
                  <div key={i} className={`rounded-lg border p-4 ${pr.use ? "border-slate-200" : "border-dashed border-slate-200 opacity-60"}`}>
                    <label className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-700">
                      <input type="checkbox" checked={pr.use} onChange={(ev) => set({ use: ev.target.checked })} className="size-4 rounded border-slate-300 text-indigo-600" />
                      {exists ? "Fill in missing details for this project" : "Add this project"}
                    </label>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <MiniField label="Name" value={pr.name} onChange={(v) => set({ name: v ?? "" })} />
                      <MiniField label="Link" value={pr.url} onChange={(v) => set({ url: v })} />
                      <MiniField label="Technologies (comma separated)" value={pr.technologies} onChange={(v) => set({ technologies: v ?? "" })} />
                      <MiniArea label="Description" value={pr.description} onChange={(v) => set({ description: v })} />
                    </div>
                    <Source text={pr.source} />
                  </div>
                );
              })}
            </div>
          </fieldset>
        )}

        {doc.text_preview && (
          <details className="group rounded-md bg-slate-50 px-3 py-2">
            <summary className="flex cursor-pointer list-none items-center gap-1 text-sm text-slate-600">
              <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden />
              Show the text we read from this file
            </summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap font-mono text-xs text-slate-600">{doc.text_preview}</pre>
          </details>
        )}

        {error && <p role="alert" className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
      </div>

      <div className="flex items-center justify-end gap-2 border-t border-slate-200 px-5 py-3">
        <button type="button" onClick={dismiss} className="rounded-md px-3 py-2 text-sm text-slate-600 hover:bg-slate-50">
          Dismiss
        </button>
        <button
          type="button"
          onClick={apply}
          disabled={saving || !profile || nothingFound}
          className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          {saving ? "Adding…" : "Add to profile"}
        </button>
      </div>
    </section>
  );
}

function Source({ text }: { text: string }) {
  return (
    <p className="mt-1 truncate font-mono text-[11px] text-slate-400" title={text}>
      Found in: “{text}”
    </p>
  );
}

function MiniArea({ label, value, onChange }: { label: string; value: string | null; onChange: (v: string | null) => void }) {
  return (
    <label className="block text-xs font-medium text-slate-600 sm:col-span-2">
      {label}
      <textarea
        rows={3}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
        className={`${inputClass} mt-1`}
      />
    </label>
  );
}

function MiniField({ label, value, onChange }: { label: string; value: string | null; onChange: (v: string | null) => void }) {
  return (
    <label className="block text-xs font-medium text-slate-600">
      {label}
      <input
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)}
        className={`${inputClass} mt-1`}
      />
    </label>
  );
}
