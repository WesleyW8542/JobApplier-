"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, CircleAlert, Sparkles, XCircle } from "lucide-react";
import { PrepareApplication } from "@/components/jobs/prepare-application";
import { api, ApiError } from "@/lib/api";
import { OUTCOME_LABELS, type Attempt } from "@/lib/ai";
import { ELIGIBILITY_LABELS, RECOMMENDATION_LABELS, scoreTone, type MatchDetail } from "@/lib/jobs";

const COMPONENT_LABELS = { skills: "Skills", role: "Role", location: "Location", type: "Job type" } as const;

/** Explains an error from AI scoring in plain words; shared with the bulk scorer. */
export function aiErrorMessage(e: unknown): { text: string; setup?: boolean } {
  if (e instanceof ApiError && e.status === 409) return { text: e.message, setup: true };
  if (e instanceof ApiError && e.status === 503) {
    const attempts = (e.data?.attempts as Attempt[] | undefined) ?? [];
    const why = attempts.map((a) => `${a.provider}: ${OUTCOME_LABELS[a.outcome] ?? a.outcome}`).join(", ");
    return { text: `${e.message}${why ? ` (${why})` : ""}` };
  }
  return { text: e instanceof Error ? e.message : "AI scoring failed." };
}

export function MatchPanel({ jobId, onChanged }: { jobId: string; onChanged: () => void }) {
  const [match, setMatch] = useState<MatchDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ text: string; setup?: boolean } | null>(null);

  useEffect(() => {
    api<MatchDetail>(`/matches/${jobId}`)
      .then(setMatch)
      .catch((e) => setError({ text: e instanceof Error ? e.message : "Couldn’t load the match." }));
  }, [jobId]);

  async function scoreWithAI() {
    setBusy(true);
    setError(null);
    try {
      setMatch(await api<MatchDetail>(`/matches/${jobId}/ai-score`, { method: "POST" }));
      onChanged();
    } catch (e) {
      setError(aiErrorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!match) return error ? <p className="text-sm text-rose-600">{error.text}</p> : null;
  const eligibility = ELIGIBILITY_LABELS[match.eligibility_status];
  const ai = match.ai_explanation;

  return (
    <section className="space-y-4 rounded-xl border border-slate-200 bg-slate-50 p-4" aria-label="Match">
      <div className="flex flex-wrap items-center gap-3">
        <span className={`rounded-lg px-2.5 py-1 text-lg font-semibold ${scoreTone(match.score)}`}>{match.score}</span>
        <div className="text-sm">
          <p className="font-medium text-slate-800">Match score</p>
          <p className="text-xs text-slate-500">
            {match.ai_score === null
              ? "From rules: skills, role, location and job type."
              : `AI ${match.ai_score} (70%) blended with rules ${match.rules_score} (30%).`}
          </p>
        </div>
        <span className={`ml-auto rounded-full px-2 py-0.5 text-xs ${eligibility.tone}`}>{eligibility.label}</span>
      </div>

      {match.relevance_score !== null && (
        <div className="flex flex-wrap items-start gap-3 rounded-lg bg-white p-3 text-sm">
          <span className={`rounded-lg px-2 py-0.5 font-semibold ${scoreTone(match.relevance_score)}`}>
            {match.relevance_score}
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-medium text-slate-800">
              Relevance to your interests ·{" "}
              {match.relevance === "relevant" ? "auto-apply" : match.relevance === "review" ? "review queue" : "skipped"}
            </p>
            {match.relevance_reason && (
              <p className="text-xs text-slate-500">
                {match.relevance_by === "ai" ? "AI: " : ""}
                {match.relevance_reason}
              </p>
            )}
            {match.description_status && match.description_status !== "fetched" && (
              <p className="text-xs text-slate-500">
                {match.description_status === "closed"
                  ? "The employer’s page says this posting is closed."
                  : match.description_status === "retry"
                    ? "The employer’s site asked us to slow down; the full posting will be read later."
                    : "The full posting couldn’t be read, so this is judged on the title."}
              </p>
            )}
          </div>
        </div>
      )}

      {match.eligibility.length > 0 && (
        <ul className="space-y-1.5">
          {match.eligibility.map((c, i) => (
            <li key={`${c.check}-${i}`} className="flex gap-2 text-sm text-slate-700">
              {c.result === "pass" && <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" aria-label="Pass" />}
              {c.result === "review" && <CircleAlert className="mt-0.5 size-4 shrink-0 text-amber-600" aria-label="Check" />}
              {c.result === "fail" && <XCircle className="mt-0.5 size-4 shrink-0 text-rose-600" aria-label="Fail" />}
              <span>
                {c.detail}
                {c.excerpt && (
                  <q className="mt-0.5 block text-xs text-slate-500 italic">{c.excerpt}</q>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {(Object.keys(COMPONENT_LABELS) as (keyof typeof COMPONENT_LABELS)[]).map((k) => {
          const c = match.rules_detail.components[k];
          return (
            <div key={k} className="text-xs text-slate-600">
              <div className="flex justify-between">
                <span>{COMPONENT_LABELS[k]}</span>
                <span>
                  {c.points}/{c.max}
                </span>
              </div>
              <div className="mt-1 h-1.5 rounded-full bg-slate-200">
                <div className="h-1.5 rounded-full bg-indigo-500" style={{ width: `${(c.points / c.max) * 100}%` }} />
              </div>
            </div>
          );
        })}
      </div>

      <div className="space-y-1 text-sm">
        {match.rules_detail.matched_skills.length > 0 && (
          <p>
            <span className="font-medium text-slate-800">Your matching skills: </span>
            {match.rules_detail.matched_skills.join(", ")}
          </p>
        )}
        {match.rules_detail.missing_skills.length > 0 && (
          <p>
            <span className="font-medium text-slate-800">Mentioned, not in your profile: </span>
            {match.rules_detail.missing_skills.join(", ")}
          </p>
        )}
        <p className="text-xs text-slate-500">{match.rules_detail.location_note}.</p>
        {match.rules_detail.limited_evidence && (
          <p className="text-xs text-amber-700">
            This posting names few specific skills, so the skills part of the score is less certain. Open the posting
            to judge it yourself.
          </p>
        )}
      </div>

      {ai && (
        <div className="space-y-2 border-t border-slate-200 pt-3 text-sm">
          <p className="font-medium text-slate-800">
            AI assessment · {RECOMMENDATION_LABELS[ai.recommendation]}
            <span className="font-normal text-slate-500">
              {" "}
              ({match.ai_provider}
              {match.ai_model ? ` · ${match.ai_model}` : ""})
            </span>
          </p>
          {match.ai_stale && (
            <p className="text-xs text-amber-700">Your profile or preferences changed since this assessment. Score again to update it.</p>
          )}
          <p className="text-slate-700">{ai.summary}</p>
          {ai.strengths.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-slate-700">
              {ai.strengths.map((s) => (
                <li key={s.point}>
                  {s.point}{" "}
                  <span className="text-xs text-slate-500" title={s.evidence.map((id) => ai.facts[id]).join("\n")}>
                    (based on: {s.evidence.map((id) => ai.facts[id]?.split(":")[0] ?? id).join(", ")})
                  </span>
                </li>
              ))}
            </ul>
          )}
          {ai.gaps.length > 0 && (
            <p>
              <span className="font-medium text-slate-800">Gaps: </span>
              {ai.gaps.join("; ")}
            </p>
          )}
          {ai.dropped_unsupported > 0 && (
            <p className="text-xs text-slate-500">
              {ai.dropped_unsupported} claim{ai.dropped_unsupported === 1 ? "" : "s"} without evidence from your profile
              {ai.dropped_unsupported === 1 ? " was" : " were"} removed.
            </p>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={scoreWithAI}
          disabled={busy}
          className="flex items-center gap-2 rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
        >
          <Sparkles className="size-4" aria-hidden />
          {busy ? "Scoring…" : ai ? "Score again with AI" : "Score with AI"}
        </button>
        <span className="text-xs text-slate-500">Uses your AI provider. Your name, contact details and work authorization are never sent.</span>
      </div>
      <PrepareApplication key={jobId} jobId={jobId} />
      {error && (
        <p className="text-sm text-rose-600">
          {error.text}{" "}
          {error.setup && (
            <Link href="/providers" className="font-medium underline">
              Set up a provider
            </Link>
          )}
        </p>
      )}
    </section>
  );
}
