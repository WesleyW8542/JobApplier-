"use client";

import { useEffect, useState } from "react";
import { LocationPicker } from "@/components/jobs/location-picker";
import { api } from "@/lib/api";
import { TYPE_LABELS, type EmploymentType, type Preferences } from "@/lib/jobs";

const split = (text: string) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

export function PreferencesPanel({ onChanged }: { onChanged: () => void }) {
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [text, setText] = useState({
    keywords: "",
    exclude_keywords: "",
    interests: "",
    target_seasons: "",
    countries: "",
  });
  const [status, setStatus] = useState<{ text: string; bad?: boolean } | null>(null);

  useEffect(() => {
    api<Preferences>("/jobs/preferences")
      .then((p) => {
        setPrefs(p);
        setText({
          keywords: p.keywords.join(", "),
          exclude_keywords: p.exclude_keywords.join(", "),
          interests: p.interests.join(", "),
          target_seasons: p.target_seasons.join(", "),
          countries: p.countries.join(", "),
        });
      })
      .catch((e) => setStatus({ text: e instanceof Error ? e.message : "Couldn’t load preferences.", bad: true }));
  }, []);

  if (!prefs) return <p className="text-sm text-slate-500">{status?.text ?? "Loading…"}</p>;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!prefs) return;
    setStatus(null);
    try {
      const saved = await api<Preferences>("/jobs/preferences", {
        method: "PUT",
        body: JSON.stringify({
          ...prefs,
          keywords: split(text.keywords),
          exclude_keywords: split(text.exclude_keywords),
          interests: split(text.interests),
          target_seasons: split(text.target_seasons),
          countries: split(text.countries),
        }),
      });
      setPrefs(saved);
      setStatus({ text: "Saved." });
      onChanged();
    } catch (err) {
      setStatus({ text: err instanceof Error ? err.message : "Couldn’t save.", bad: true });
    }
  }

  const field = (key: keyof typeof text, label: string, hint: string) => (
    <label className="block text-sm">
      <span className="font-medium text-slate-800">{label}</span>
      <input
        value={text[key]}
        onChange={(e) => setText({ ...text, [key]: e.target.value })}
        className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2"
      />
      <span className="mt-1 block text-xs text-slate-500">{hint}</span>
    </label>
  );

  type NumberKey = "max_experience_years" | "apply_within_days" | "apply_min_score" | "review_min_score";
  const number = (key: NumberKey, label: string, min: number, max: number) => (
    <label className="block text-sm">
      <span className="font-medium text-slate-800">{label}</span>
      <input
        type="number"
        min={min}
        max={max}
        value={prefs[key]}
        onChange={(e) => setPrefs({ ...prefs, [key]: Number(e.target.value) })}
        className="mt-1 w-28 rounded-lg border border-slate-300 px-3 py-2"
      />
    </label>
  );

  const toggleType = (t: EmploymentType) =>
    setPrefs({
      ...prefs,
      employment_types: prefs.employment_types.includes(t)
        ? prefs.employment_types.filter((x) => x !== t)
        : [...prefs.employment_types, t],
    });

  return (
    <form onSubmit={save} className="max-w-2xl space-y-4 rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-sm text-slate-600">
        Used for match scores and the “Matches my preferences” filter. Skills come from your Candidate Profile.
      </p>
      {field("keywords", "Title keywords", "Comma separated. A job matches if its title contains any of these.")}
      {field("exclude_keywords", "Exclude titles with", "Comma separated, e.g. senior, staff, manager.")}
      <LocationPicker value={prefs.locations} onChange={(locations) => setPrefs({ ...prefs, locations })} />
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={prefs.remote_ok}
          onChange={(e) => setPrefs({ ...prefs, remote_ok: e.target.checked })}
          className="size-4 rounded border-slate-300 text-indigo-600"
        />
        Include remote jobs wherever they are based
      </label>
      <fieldset>
        <legend className="text-sm font-medium text-slate-800">Job types</legend>
        <div className="mt-1 flex flex-wrap gap-3">
          {(Object.keys(TYPE_LABELS) as EmploymentType[]).map((t) => (
            <label key={t} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={prefs.employment_types.includes(t)}
                onChange={() => toggleType(t)}
                className="size-4 rounded border-slate-300 text-indigo-600"
              />
              {TYPE_LABELS[t]}
            </label>
          ))}
        </div>
        <span className="mt-1 block text-xs text-slate-500">None selected means any type.</span>
      </fieldset>
      <label className="block text-sm">
        <span className="font-medium text-slate-800">Posted within (days)</span>
        <input
          type="number"
          min={1}
          max={365}
          value={prefs.max_age_days}
          onChange={(e) => setPrefs({ ...prefs, max_age_days: Number(e.target.value) })}
          className="mt-1 w-28 rounded-lg border border-slate-300 px-3 py-2"
        />
        <span className="mt-1 block text-xs text-slate-500">Jobs with an unknown posting date stay visible, labelled.</span>
      </label>
      <label className="block text-sm">
        <span className="font-medium text-slate-800">Recommend jobs scoring at least</span>
        <input
          type="number"
          min={0}
          max={100}
          value={prefs.min_score}
          onChange={(e) => setPrefs({ ...prefs, min_score: Number(e.target.value) })}
          className="mt-1 w-28 rounded-lg border border-slate-300 px-3 py-2"
        />
        <span className="mt-1 block text-xs text-slate-500">
          Used by the “Recommended” filter. Jobs with a requirement you don’t meet are never recommended.
        </span>
      </label>
      <fieldset className="space-y-4 border-t border-slate-200 pt-4">
        <legend className="pt-2 text-sm font-semibold text-slate-900">Screening for auto-apply</legend>
        <p className="text-sm text-slate-600">
          Each posting is read in full. A role that fails a requirement you can’t meet (a PhD, a graduation window,
          years of experience, another country) is never applied to, whatever it scores. Degree, major and graduation
          date come from your Candidate Profile.
        </p>
        {field("interests", "Career interests", "Comma separated, e.g. Software Engineering, Backend Engineering, Applied AI. Empty uses those defaults.")}
        {field("target_seasons", "Internship seasons", "Comma separated, e.g. Summer 2027. Roles that name a different season are skipped. Empty means any.")}
        {field("countries", "Countries", "Comma separated, e.g. United States. Roles based only elsewhere are skipped. Empty means any.")}
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={prefs.internships_only}
            onChange={(e) => setPrefs({ ...prefs, internships_only: e.target.checked })}
            className="size-4 rounded border-slate-300 text-indigo-600"
          />
          Internships and co-ops only (skip new-grad, full-time and apprenticeship roles)
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          {number("max_experience_years", "Most years of experience a role may require", 0, 20)}
          {number("apply_within_days", "Apply to roles posted within (days)", 1, 120)}
          {number("apply_min_score", "Apply automatically at relevance", 0, 100)}
          {number("review_min_score", "Review queue from relevance", 0, 100)}
        </div>
        <span className="block text-xs text-slate-500">
          Relevance is 0–100 fit with your interests. At or above the first number roles are applied to; between the
          two they wait in the review queue; below, they’re skipped.
        </span>
      </fieldset>
      <div className="flex items-center gap-3">
        <button type="submit" className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700">
          Save preferences
        </button>
        {status && <span className={`text-sm ${status.bad ? "text-rose-600" : "text-slate-600"}`}>{status.text}</span>}
      </div>
    </form>
  );
}
