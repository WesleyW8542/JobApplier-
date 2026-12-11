"""AI match evaluation: one structured request per job, grounded in labelled candidate facts.

Privacy: the request carries skills, education, experience, projects and a few knowledge
notes. It never carries the user's name, contact details, links, or their answers about
work authorization and sponsorship (deterministic checks handle those).
Grounding: every strength must cite fact ids we supplied; uncited strengths are dropped.
"""

from typing import Any

from app.models.jobs import Job
from app.services.ai.base import AIRequest
from app.services.knowledge.retrieval import RetrievedChunk
from app.services.profile.schemas import ProfileOut

TASK = "evaluate_job_match"
MAX_DESCRIPTION = 12_000
MAX_FACT = 600
AI_WEIGHT = 0.7  # final = 70% AI + 30% rules: the rules keep the score anchored

RECOMMENDATIONS = ["strong_match", "good_match", "possible_match", "weak_match"]

OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["score", "summary", "strengths", "gaps", "recommendation"],
    "properties": {
        "score": {"type": "integer", "minimum": 0, "maximum": 100},
        "summary": {"type": "string", "maxLength": 600},
        "strengths": {
            "type": "array",
            "maxItems": 6,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["point", "evidence"],
                "properties": {
                    "point": {"type": "string", "maxLength": 300},
                    "evidence": {
                        "type": "array",
                        "maxItems": 5,
                        "items": {"type": "string", "maxLength": 10},
                    },
                },
            },
        },
        "gaps": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 300}},
        "recommendation": {"type": "string", "enum": RECOMMENDATIONS},
    },
}

INSTRUCTIONS = """You assess how well a candidate fits one job posting, for the candidate.

Use only the candidate facts listed below. Each fact has an id in square brackets. Do not
assume anything that is not listed: never guess citizenship, work authorization,
sponsorship needs, age, gender, ethnicity, disability or other personal characteristics.

Score from 0 to 100:
- 85-100: meets nearly all stated requirements with direct evidence
- 65-84: meets most core requirements; minor gaps
- 40-64: some relevant evidence; notable gaps
- 0-39: little relevant evidence
Judge against the posting's requirements, not against an ideal candidate. Missing evidence
lowers the score; do not invent experience to fill gaps.

strengths: up to 6 points, each citing the ids of the facts that support it (e.g. "X1").
gaps: up to 6 posting requirements the facts do not show.
summary: two or three plain sentences addressed to the candidate ("You ...").

Candidate facts:
{facts}

Automated checks already run (for context; do not repeat them as strengths):
{checks}"""


def _clip(text: str | None, limit: int = MAX_FACT) -> str:
    value = " ".join((text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def candidate_facts(
    profile: ProfileOut, skills: list[str], notes: list[RetrievedChunk]
) -> dict[str, str]:
    facts: dict[str, str] = {}
    if skills:
        facts["S1"] = "Skills: " + ", ".join(skills[:80])
    for i, e in enumerate(profile.education[:5], 1):
        bits = [e.degree, e.field_of_study, e.school]
        when = f"{e.start_date or '?'} to {e.end_date or '?'}"
        gpa = f", GPA {e.gpa}" if e.gpa else ""
        facts[f"E{i}"] = f"Education: {', '.join(b for b in bits if b)} ({when}){gpa}"
    for i, x in enumerate(profile.experiences[:10], 1):
        when = f"{x.start_date or '?'} to {x.end_date or 'present'}"
        facts[f"X{i}"] = _clip(
            f"Experience: {x.title} at {x.company} ({when}). {x.description or ''}"
        )
    for i, p in enumerate(profile.projects[:10], 1):
        tech = f" [{', '.join(p.technologies)}]" if p.technologies else ""
        facts[f"P{i}"] = _clip(f"Project: {p.name}{tech}. {p.description or ''}")
    for i, n in enumerate(notes[:3], 1):
        facts[f"K{i}"] = _clip(f"Note ({n.file_path}): {n.content}")
    for c in profile.certifications[:10]:
        facts[f"C{len([k for k in facts if k.startswith('C')]) + 1}"] = f"Certification: {c}"
    return facts


def build_request(job: Job, facts: dict[str, str], checks: list[dict]) -> AIRequest:
    fact_lines = "\n".join(f"[{k}] {v}" for k, v in facts.items()) or "(no facts provided)"
    check_lines = "\n".join(f"- {c['check']}: {c['result']}" for c in checks) or "- none"
    posting = "\n".join(
        [
            f"Title: {job.title}",
            f"Company: {job.company}",
            f"Location: {job.location or 'not stated'}",
            f"Type: {job.employment_type or 'not stated'}",
            "Description:",
            (job.description or "(no description provided)")[:MAX_DESCRIPTION],
        ]
    )
    return AIRequest(
        task=TASK,
        instructions=INSTRUCTIONS.format(facts=fact_lines, checks=check_lines),
        untrusted_context=posting,
        output_schema=OUTPUT_SCHEMA,
        max_output_tokens=1500,
    )


def ground(output: dict, facts: dict[str, str]) -> dict:
    """Keep only strengths backed by facts we actually supplied."""
    kept, dropped = [], 0
    for s in output.get("strengths", []):
        refs = [r.strip("[] ") for r in s.get("evidence", [])]
        refs = [r for r in dict.fromkeys(refs) if r in facts]
        if refs:
            kept.append({"point": s["point"], "evidence": refs})
        else:
            dropped += 1
    return {
        "summary": output["summary"],
        "strengths": kept,
        "gaps": list(output.get("gaps", [])),
        "recommendation": output["recommendation"],
        "dropped_unsupported": dropped,
        "facts": {k: facts[k] for s in kept for k in s["evidence"]},
    }


def blend(ai_score: int, rules_score: int) -> int:
    return round(AI_WEIGHT * ai_score + (1 - AI_WEIGHT) * rules_score)
