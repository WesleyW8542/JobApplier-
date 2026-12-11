"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Check, Plus, ShieldAlert, Trash2 } from "lucide-react";
import { Field, inputClass, Section, TagInput, TextArea, TextField } from "@/components/form";
import { api, ApiError } from "@/lib/api";
import {
  EMPLOYMENT_TYPES,
  WORK_AUTH_LABELS,
  emptyEducation,
  emptyExperience,
  emptyProject,
  type Profile,
  type WorkAuthorization,
} from "@/lib/profile";

type SaveState = { kind: "idle" } | { kind: "saving" } | { kind: "saved" } | { kind: "error"; message: string };

const MONTH_HINT = "YYYY-MM";

export function ProfileEditor() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [save, setSave] = useState<SaveState>({ kind: "idle" });
  const [errors, setErrors] = useState<Record<string, string>>({});

  useEffect(() => {
    api<Profile>("/profile")
      .then(setProfile)
      .catch((e) => setLoadError(e instanceof Error ? e.message : "Couldn’t load your profile."));
  }, []);

  // Warn before leaving with unsaved edits.
  useEffect(() => {
    if (!dirty) return;
    const handler = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [dirty]);

  if (loadError) return <p className="rounded-md bg-rose-50 px-4 py-3 text-sm text-rose-700">{loadError}</p>;
  if (!profile) return <p className="text-sm text-slate-500" aria-live="polite">Loading profile…</p>;

  function update(patch: Partial<Profile>) {
    setProfile((p) => (p ? { ...p, ...patch } : p));
    setDirty(true);
    if (save.kind === "saved") setSave({ kind: "idle" });
  }

  function updateItem<K extends "education" | "experiences" | "projects">(
    key: K,
    index: number,
    patch: Partial<Profile[K][number]>,
  ) {
    const list = [...profile![key]] as Profile[K][number][];
    list[index] = { ...list[index], ...patch };
    update({ [key]: list } as Partial<Profile>);
  }

  function removeItem(key: "education" | "experiences" | "projects", index: number) {
    update({ [key]: profile![key].filter((_, i) => i !== index) } as Partial<Profile>);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    setSave({ kind: "saving" });
    setErrors({});
    try {
      const saved = await api<Profile>("/profile", { method: "PUT", body: JSON.stringify(profile) });
      setProfile(saved);
      setDirty(false);
      setSave({ kind: "saved" });
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors(err.fieldErrors);
        setSave({ kind: "error", message: err.message });
      } else {
        setSave({ kind: "error", message: "Couldn’t save. Try again." });
      }
    }
  }

  const err = (path: string) => errors[path];

  return (
    <form onSubmit={onSubmit} className="space-y-6 pb-24" noValidate>
      <Section title="Contact" description="Used to fill standard application fields.">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Full name" value={profile.full_name} onChange={(v) => update({ full_name: v })} error={err("full_name")} />
          <TextField label="Email for applications" type="email" value={profile.email} onChange={(v) => update({ email: v })} error={err("email")} />
          <TextField label="Phone" type="tel" value={profile.phone} onChange={(v) => update({ phone: v })} error={err("phone")} />
          <TextField label="Location" placeholder="City, State" value={profile.location} onChange={(v) => update({ location: v })} error={err("location")} />
          <TextField label="LinkedIn" type="url" placeholder="https://linkedin.com/in/…" value={profile.linkedin_url} onChange={(v) => update({ linkedin_url: v })} error={err("linkedin_url")} />
          <TextField label="GitHub" type="url" placeholder="https://github.com/…" value={profile.github_url} onChange={(v) => update({ github_url: v })} error={err("github_url")} />
          <TextField label="Personal website" type="url" value={profile.website_url} onChange={(v) => update({ website_url: v })} error={err("website_url")} className="sm:col-span-2" />
        </div>
      </Section>

      <Section title="Work eligibility" description="Only what you state here is ever used. The agent never guesses these answers.">
        <div className="mb-4 flex gap-2 rounded-md bg-amber-50 px-3 py-2.5 text-sm text-amber-800">
          <ShieldAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          <p>Leave a field as <em>Not answered</em> and applications that ask will pause for you to answer instead.</p>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Work authorization" error={err("work_authorization")}>
            {(id) => (
              <select
                id={id}
                value={profile.work_authorization ?? ""}
                onChange={(e) => update({ work_authorization: (e.target.value || null) as WorkAuthorization | null })}
                className={inputClass}
              >
                <option value="">Not answered</option>
                {Object.entries(WORK_AUTH_LABELS).map(([v, label]) => (
                  <option key={v} value={v}>{label}</option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Will you require visa sponsorship?">
            {(id) => (
              <select
                id={id}
                value={profile.requires_sponsorship === null ? "" : String(profile.requires_sponsorship)}
                onChange={(e) => update({ requires_sponsorship: e.target.value === "" ? null : e.target.value === "true" })}
                className={inputClass}
              >
                <option value="">Not answered</option>
                <option value="false">No</option>
                <option value="true">Yes</option>
              </select>
            )}
          </Field>
        </div>
      </Section>

      <Section
        title="Education"
        action={<AddButton onClick={() => update({ education: [...profile.education, emptyEducation()] })} label="Add education" />}
      >
        {profile.education.length === 0 && <EmptyList text="No education added yet." />}
        <div className="divide-y divide-slate-100">
          {profile.education.map((ed, i) => (
            <ItemRow key={i} onRemove={() => removeItem("education", i)} label={`education entry ${i + 1}`}>
              <TextField required label="School" value={ed.school} onChange={(v) => updateItem("education", i, { school: v ?? "" })} error={err(`education.${i}.school`)} className="sm:col-span-2" />
              <TextField label="Degree" placeholder="B.S." value={ed.degree} onChange={(v) => updateItem("education", i, { degree: v })} error={err(`education.${i}.degree`)} />
              <TextField label="Field of study" value={ed.field_of_study} onChange={(v) => updateItem("education", i, { field_of_study: v })} error={err(`education.${i}.field_of_study`)} />
              <TextField label="Start" type="month" hint={MONTH_HINT} value={ed.start_date} onChange={(v) => updateItem("education", i, { start_date: v })} error={err(`education.${i}.start_date`)} />
              <TextField label="End or expected graduation" type="month" hint={MONTH_HINT} value={ed.end_date} onChange={(v) => updateItem("education", i, { end_date: v })} error={err(`education.${i}.end_date`)} />
              <TextField label="GPA" placeholder="e.g. 3.8/4.0" hint="Optional. Only shared where you allow it." value={ed.gpa} onChange={(v) => updateItem("education", i, { gpa: v })} error={err(`education.${i}.gpa`)} />
            </ItemRow>
          ))}
        </div>
      </Section>

      <Section
        title="Experience"
        action={<AddButton onClick={() => update({ experiences: [...profile.experiences, emptyExperience()] })} label="Add experience" />}
      >
        {profile.experiences.length === 0 && <EmptyList text="No experience added yet." />}
        <div className="divide-y divide-slate-100">
          {profile.experiences.map((ex, i) => (
            <ItemRow key={i} onRemove={() => removeItem("experiences", i)} label={`experience entry ${i + 1}`}>
              <TextField required label="Company" value={ex.company} onChange={(v) => updateItem("experiences", i, { company: v ?? "" })} error={err(`experiences.${i}.company`)} />
              <TextField required label="Title" value={ex.title} onChange={(v) => updateItem("experiences", i, { title: v ?? "" })} error={err(`experiences.${i}.title`)} />
              <TextField label="Location" value={ex.location} onChange={(v) => updateItem("experiences", i, { location: v })} error={err(`experiences.${i}.location`)} className="sm:col-span-2" />
              <TextField label="Start" type="month" hint={MONTH_HINT} value={ex.start_date} onChange={(v) => updateItem("experiences", i, { start_date: v })} error={err(`experiences.${i}.start_date`)} />
              <TextField label="End" type="month" hint="Leave empty if current" value={ex.end_date} onChange={(v) => updateItem("experiences", i, { end_date: v })} error={err(`experiences.${i}.end_date`)} />
              <TextArea label="What you did" hint="Describe what you contributed so JobApplier can use it in application drafts." value={ex.description} onChange={(v) => updateItem("experiences", i, { description: v })} error={err(`experiences.${i}.description`)} />
            </ItemRow>
          ))}
        </div>
      </Section>

      <Section
        title="Projects"
        action={<AddButton onClick={() => update({ projects: [...profile.projects, emptyProject()] })} label="Add project" />}
      >
        {profile.projects.length === 0 && <EmptyList text="No projects added yet." />}
        <div className="divide-y divide-slate-100">
          {profile.projects.map((pr, i) => (
            <ItemRow key={i} onRemove={() => removeItem("projects", i)} label={`project ${i + 1}`}>
              <TextField required label="Name" value={pr.name} onChange={(v) => updateItem("projects", i, { name: v ?? "" })} error={err(`projects.${i}.name`)} />
              <TextField label="Link" type="url" value={pr.url} onChange={(v) => updateItem("projects", i, { url: v })} error={err(`projects.${i}.url`)} />
              <TagInput label="Technologies" values={pr.technologies} onChange={(v) => updateItem("projects", i, { technologies: v })} error={err(`projects.${i}.technologies`)} />
              <TextArea label="Description" value={pr.description} onChange={(v) => updateItem("projects", i, { description: v })} error={err(`projects.${i}.description`)} />
            </ItemRow>
          ))}
        </div>
      </Section>

      <Section title="Skills & qualifications">
        <div className="grid gap-4 sm:grid-cols-2">
          <TagInput label="Technical skills" placeholder="Python, React, SQL…" values={profile.skills} onChange={(v) => update({ skills: v })} error={err("skills")} />
          <TagInput label="Certifications" values={profile.certifications} onChange={(v) => update({ certifications: v })} error={err("certifications")} />
          <TagInput label="Languages" placeholder="English, Spanish…" values={profile.languages} onChange={(v) => update({ languages: v })} error={err("languages")} />
        </div>
      </Section>

      <Section title="Preferences" description="Where and how you want to work. Job targeting arrives with Job Discovery.">
        <div className="grid gap-4 sm:grid-cols-2">
          <TagInput label="Preferred locations" placeholder="Remote, New York, NY…" values={profile.preferred_locations} onChange={(v) => update({ preferred_locations: v })} error={err("preferred_locations")} />
          <fieldset className="sm:col-span-2">
            <legend className="mb-2 text-sm font-medium text-slate-700">Employment types</legend>
            <div className="flex flex-wrap gap-2">
              {EMPLOYMENT_TYPES.map((t) => {
                const on = profile.employment_types.includes(t);
                return (
                  <label key={t} className={`cursor-pointer rounded-full px-3 py-1 text-sm ring-1 ring-inset ${on ? "bg-indigo-50 text-indigo-700 ring-indigo-200" : "text-slate-600 ring-slate-300 hover:bg-slate-50"}`}>
                    <input
                      type="checkbox"
                      className="sr-only"
                      checked={on}
                      onChange={() => update({ employment_types: on ? profile.employment_types.filter((x) => x !== t) : [...profile.employment_types, t] })}
                    />
                    {t}
                  </label>
                );
              })}
            </div>
          </fieldset>
          <TextField label="Salary expectation" placeholder="e.g. $30–40/hour" hint="Used for salary questions when a role doesn't post its pay." value={profile.salary_expectation} onChange={(v) => update({ salary_expectation: v })} error={err("salary_expectation")} />
          <Field label="Minimum pay ($ per hour)" hint="Jobs that post pay below this are skipped. Jobs that don't post pay still show." error={err("min_hourly_pay")}>
            {(id, describedBy) => (
              <input
                id={id}
                type="number"
                min={0}
                max={1000}
                step="0.5"
                inputMode="decimal"
                placeholder="e.g. 25"
                value={profile.min_hourly_pay ?? ""}
                aria-describedby={describedBy}
                aria-invalid={err("min_hourly_pay") ? true : undefined}
                onChange={(e) => update({ min_hourly_pay: e.target.value === "" ? null : Number(e.target.value) })}
                className={inputClass}
              />
            )}
          </Field>
          <TextField label="Availability" placeholder="e.g. Summer 2027, 40 hrs/week" value={profile.availability} onChange={(v) => update({ availability: v })} error={err("availability")} />
        </div>
      </Section>

      <div className="fixed inset-x-0 bottom-0 z-10 border-t border-slate-200 bg-white/90 backdrop-blur lg:left-64">
        <div className="mx-auto flex max-w-6xl items-center justify-end gap-4 px-6 py-3">
          <p className="text-sm" aria-live="polite">
            {save.kind === "saving" && <span className="text-slate-500">Saving…</span>}
            {save.kind === "saved" && (
              <span className="inline-flex items-center gap-1 text-emerald-700"><Check className="size-4" aria-hidden />Saved</span>
            )}
            {save.kind === "error" && <span className="text-rose-600">{save.message}</span>}
            {save.kind === "idle" && dirty && <span className="text-slate-500">Unsaved changes</span>}
          </p>
          <button
            type="submit"
            disabled={save.kind === "saving" || !dirty}
            className="rounded-md bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
          >
            Save profile
          </button>
        </div>
      </div>
    </form>
  );
}

function AddButton({ onClick, label }: { onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex shrink-0 items-center gap-1 rounded-md px-2.5 py-1.5 text-sm font-medium text-indigo-600 hover:bg-indigo-50"
    >
      <Plus className="size-4" aria-hidden />
      {label}
    </button>
  );
}

function ItemRow({ children, onRemove, label }: { children: ReactNode; onRemove: () => void; label: string }) {
  return (
    <div className="py-5 first:pt-0 last:pb-0">
      <div className="relative grid gap-4 pr-10 sm:grid-cols-2">
        {children}
        <button
          type="button"
          onClick={onRemove}
          className="absolute right-0 top-0 rounded-md p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
          aria-label={`Remove ${label}`}
        >
          <Trash2 className="size-4" aria-hidden />
        </button>
      </div>
    </div>
  );
}

function EmptyList({ text }: { text: string }) {
  return <p className="text-sm text-slate-400">{text}</p>;
}
