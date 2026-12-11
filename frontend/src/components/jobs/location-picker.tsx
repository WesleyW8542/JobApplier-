"use client";

import { useState } from "react";
import { X } from "lucide-react";

/** Mirrors backend/app/services/discovery/places.py: states match by name or code. */
export const US_STATES = [
  "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado", "Connecticut", "Delaware",
  "District of Columbia", "Florida", "Georgia", "Hawaii", "Idaho", "Illinois", "Indiana", "Iowa",
  "Kansas", "Kentucky", "Louisiana", "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
  "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada", "New Hampshire", "New Jersey",
  "New Mexico", "New York", "North Carolina", "North Dakota", "Ohio", "Oklahoma", "Oregon",
  "Pennsylvania", "Rhode Island", "South Carolina", "South Dakota", "Tennessee", "Texas", "Utah",
  "Vermont", "Virginia", "Washington", "West Virginia", "Wisconsin", "Wyoming",
];

const QUICK_PICKS: Record<string, { label: string; places: string[] }> = {
  "quick:ca-ny": { label: "California + New York (top tech hubs)", places: ["California", "New York"] },
  "quick:hubs": {
    label: "Major tech hubs (CA, NY, WA, MA, TX)",
    places: ["California", "New York", "Washington", "Massachusetts", "Texas"],
  },
};
const OTHER = "other";

/** Pick locations from a dropdown; each choice shows as a removable chip. */
export function LocationPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const [choice, setChoice] = useState("");
  const [custom, setCustom] = useState("");

  const add = (places: string[]) => {
    const seen = new Set(value.map((v) => v.toLowerCase()));
    onChange([...value, ...places.filter((p) => p.trim() && !seen.has(p.toLowerCase()))]);
  };

  function pick(next: string) {
    if (next === OTHER) {
      setChoice(OTHER);
      return;
    }
    setChoice("");
    if (QUICK_PICKS[next]) add(QUICK_PICKS[next].places);
    else if (next) add([next]);
  }

  function addCustom() {
    if (!custom.trim()) return;
    add([custom.trim()]);
    setCustom("");
    setChoice("");
  }

  return (
    <div className="block text-sm">
      <label htmlFor="location-picker" className="font-medium text-slate-800">Locations</label>
      <select
        id="location-picker"
        value={choice}
        onChange={(e) => pick(e.target.value)}
        className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
      >
        <option value="">Add a location…</option>
        <optgroup label="Quick picks">
          {Object.entries(QUICK_PICKS).map(([key, q]) => (
            <option key={key} value={key}>{q.label}</option>
          ))}
        </optgroup>
        <optgroup label="States">
          {US_STATES.map((s) => (
            <option key={s} value={s} disabled={value.includes(s)}>{s}</option>
          ))}
        </optgroup>
        <option value={OTHER}>Other city or place…</option>
      </select>
      {choice === OTHER && (
        <div className="mt-2 flex gap-2">
          <input
            autoFocus
            aria-label="City or place"
            value={custom}
            placeholder="e.g. Boston or Seattle"
            onChange={(e) => setCustom(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addCustom();
              }
            }}
            className="w-full rounded-lg border border-slate-300 px-3 py-2"
          />
          <button type="button" onClick={addCustom} className="rounded-lg border border-slate-300 px-3 py-2 text-sm hover:bg-slate-50">
            Add
          </button>
        </div>
      )}
      {value.length > 0 && (
        <ul className="mt-2 flex flex-wrap gap-2" aria-label="Chosen locations">
          {value.map((place) => (
            <li key={place} className="inline-flex items-center gap-1 rounded-full bg-indigo-50 py-1 pl-3 pr-1 text-sm text-indigo-700 ring-1 ring-inset ring-indigo-200">
              {place}
              <button
                type="button"
                onClick={() => onChange(value.filter((v) => v !== place))}
                className="rounded-full p-0.5 hover:bg-indigo-100"
                aria-label={`Remove ${place}`}
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <span className="mt-1 block text-xs text-slate-500">
        A state matches every city in it (e.g. California matches “San Francisco, CA”). None chosen means anywhere.
      </span>
    </div>
  );
}
