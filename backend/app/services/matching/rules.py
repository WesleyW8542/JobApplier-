"""Deterministic matching: hard eligibility checks, then a transparent rules score.

Eligibility only compares a posting with answers the user gave explicitly. An unanswered
question is never assumed either way; it becomes "review" so the user decides.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field

from app.models.jobs import Job, JobPreferences
from app.services.discovery import places
from app.services.discovery.sources.common import guess_employment_type
from app.services.matching.pay import money, parse_pay
from app.services.matching.signals import PostingSignals, canonical_skill, mentions, read_posting
from app.services.profile.schemas import ProfileOut

WEIGHTS = {"skills": 50, "role": 20, "location": 15, "type": 15}
MAX_LISTED_SKILLS = 15
# A posting naming fewer skills than this gives limited evidence: its skill credit is pulled
# toward neutral so one matching word in a bare title can't produce a top score.
FULL_EVIDENCE_SKILLS = 3
# Bump when scoring or eligibility logic changes, so stored results are recomputed.
RULES_VERSION = "4"


@dataclass
class Candidate:
    """The facts matching may use. Contact details are deliberately absent."""

    skills: list[str] = field(default_factory=list)
    requires_sponsorship: bool | None = None
    work_authorization: str | None = None
    graduation_year: int | None = None
    has_doctorate: bool = False
    keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    remote_ok: bool = True
    employment_types: list[str] = field(default_factory=list)
    min_hourly_pay: float | None = None

    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


def build_candidate(profile: ProfileOut, prefs: JobPreferences | None) -> Candidate:
    tags = list(profile.skills) + [t for p in profile.projects for t in p.technologies]
    skills = list(dict.fromkeys(canonical_skill(t) for t in tags if t.strip()))
    years = [int(e.end_date[:4]) for e in profile.education if e.end_date]
    doctorate = any(
        e.degree and any(w in e.degree.lower() for w in ("phd", "ph.d", "doctor"))
        for e in profile.education
    )
    raw_types = (
        prefs.employment_types if prefs and prefs.employment_types else profile.employment_types
    )
    types = [t.value for t in (guess_employment_type(r, "") for r in raw_types) if t]
    return Candidate(
        skills=skills,
        requires_sponsorship=profile.requires_sponsorship,
        work_authorization=(
            profile.work_authorization.value if profile.work_authorization else None
        ),
        graduation_year=max(years) if years else None,
        has_doctorate=doctorate,
        keywords=list(prefs.keywords) if prefs else [],
        exclude_keywords=list(prefs.exclude_keywords) if prefs else [],
        locations=list(
            prefs.locations if prefs and prefs.locations else profile.preferred_locations
        ),
        remote_ok=prefs.remote_ok if prefs else True,
        employment_types=sorted(set(types)),
        min_hourly_pay=float(profile.min_hourly_pay) if profile.min_hourly_pay else None,
    )


def job_fingerprint_for_match(job: Job) -> str:
    parts = [
        job.title,
        job.description or "",
        job.location or "",
        str(job.remote),
        job.employment_type or "",
        job.status,
        job.salary_text or "",
    ]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def inputs_hash(candidate_fp: str, job: Job) -> str:
    key = f"{RULES_VERSION}:{candidate_fp}:{job_fingerprint_for_match(job)}"
    return hashlib.sha256(key.encode()).hexdigest()


def _check(check: str, result: str, detail: str) -> dict:
    return {"check": check, "result": result, "detail": detail}


def eligibility(job: Job, c: Candidate, s: PostingSignals) -> tuple[str, list[dict]]:
    checks: list[dict] = []
    if job.status != "open":
        checks.append(_check("listing", "fail", "The posting is no longer listed."))
    for word in c.exclude_keywords:
        if mentions(job.title, word):
            checks.append(
                _check(
                    "excluded_title", "fail", f"The title contains “{word}”, which you excluded."
                )
            )
            break
    if s.no_sponsorship:
        if c.requires_sponsorship is True:
            checks.append(
                _check(
                    "sponsorship",
                    "fail",
                    "The posting says it doesn't sponsor visas, and your profile "
                    "says you need sponsorship.",
                )
            )
        elif c.requires_sponsorship is None:
            checks.append(
                _check(
                    "sponsorship",
                    "review",
                    "The posting says it doesn't sponsor visas. You haven't said "
                    "whether you need sponsorship (Candidate Profile).",
                )
            )
        else:
            checks.append(
                _check(
                    "sponsorship",
                    "pass",
                    "The posting doesn't sponsor visas; you said you don't need it.",
                )
            )
    if s.citizenship_required:
        if c.work_authorization in {"visa_holder", "not_authorized"}:
            checks.append(
                _check(
                    "citizenship",
                    "fail",
                    "The posting requires U.S. citizenship, which your work "
                    "authorization answer doesn't meet.",
                )
            )
        else:
            # "Citizen or permanent resident" can't tell the two apart, so the user confirms.
            checks.append(
                _check(
                    "citizenship",
                    "review",
                    "The posting requires U.S. citizenship. Confirm you meet this.",
                )
            )
    if s.clearance:
        checks.append(
            _check(
                "clearance",
                "review",
                "The posting mentions a security clearance. We don't track "
                "clearances, so check this yourself.",
            )
        )
    if s.mentions_phd and not c.has_doctorate:
        checks.append(
            _check(
                "degree",
                "review",
                "The posting mentions a PhD. Check whether it's required or only preferred.",
            )
        )
    if s.graduation_years and c.graduation_year:
        if c.graduation_year not in s.graduation_years:
            years = ", ".join(str(y) for y in s.graduation_years)
            checks.append(
                _check(
                    "graduation",
                    "review",
                    f"The posting mentions graduation in {years}; your expected "
                    f"graduation is {c.graduation_year}.",
                )
            )
        else:
            checks.append(
                _check(
                    "graduation",
                    "pass",
                    f"Your graduation year ({c.graduation_year}) is mentioned.",
                )
            )
    if c.min_hourly_pay:
        pay = parse_pay(job.salary_text, job.description)
        minimum = f"{money(c.min_hourly_pay)} per hour"
        if pay is None:
            pass  # unposted pay never blocks a job; the user can still decide
        elif pay.hourly_high < c.min_hourly_pay:
            checks.append(
                _check(
                    "pay",
                    "fail",
                    f"The posted pay ({pay.label()}) is below your minimum ({minimum}).",
                )
            )
        elif pay.hourly_low < c.min_hourly_pay:
            checks.append(
                _check(
                    "pay",
                    "pass",
                    f"Only the top of the posted range ({pay.label()}) meets your "
                    f"minimum ({minimum}).",
                )
            )
        else:
            checks.append(
                _check(
                    "pay",
                    "pass",
                    f"The posted pay ({pay.label()}) meets your minimum ({minimum}).",
                )
            )
    results = {ch["result"] for ch in checks}
    status = (
        "ineligible" if "fail" in results else "needs_review" if "review" in results else "eligible"
    )
    return status, checks


def _in_place(location: str, preference: str) -> bool:
    state = places.matches(location, preference)
    return mentions(location, preference) if state is None else state


def rules_score(job: Job, c: Candidate, s: PostingSignals) -> tuple[int, dict]:
    text = f"{job.title}\n{job.description or ''}"
    mine = {k.lower() for k in c.skills}
    wanted = s.skills
    matched = [k for k in wanted if k.lower() in mine]
    # User skills outside our dictionary still count when the posting names them.
    extra = [k for k in c.skills if k not in wanted and len(k) > 2 and mentions(text, k)]
    missing = [k for k in wanted if k.lower() not in mine]
    ratio = (
        min(1.0, (len(matched) + len(extra)) / len(wanted)) if wanted else (1.0 if extra else 0.0)
    )
    evidence = min(1.0, len(wanted) / FULL_EVIDENCE_SKILLS)
    skills = WEIGHTS["skills"] * ((1 - evidence) * 0.5 + evidence * ratio)

    if c.keywords:
        hits = [k for k in c.keywords if mentions(job.title, k)]
        role = WEIGHTS["role"] if hits else 0.0
    else:
        hits, role = [], WEIGHTS["role"] / 2

    loc = job.location or ""
    if job.remote and c.remote_ok:
        location, loc_note = WEIGHTS["location"], "Remote"
    elif not c.locations:
        location, loc_note = WEIGHTS["location"] / 2, "No location preference set"
    elif any(_in_place(loc, p) for p in c.locations):
        location, loc_note = WEIGHTS["location"], "In a preferred location"
    else:
        location, loc_note = 0.0, "Outside your preferred locations"

    if not c.employment_types or not job.employment_type:
        kind = WEIGHTS["type"] / 2
    else:
        kind = WEIGHTS["type"] if job.employment_type in c.employment_types else 0.0

    parts = {"skills": skills, "role": role, "location": location, "type": kind}
    detail = {
        "components": {k: {"points": round(v), "max": WEIGHTS[k]} for k, v in parts.items()},
        "matched_skills": (matched + extra)[:MAX_LISTED_SKILLS],
        "missing_skills": missing[:MAX_LISTED_SKILLS],
        "title_keywords": hits,
        "location_note": loc_note,
        "limited_evidence": evidence < 1.0,
    }
    return round(sum(parts.values())), detail


def evaluate(job: Job, c: Candidate) -> tuple[str, list[dict], int, dict]:
    signals = read_posting(job.title, job.description or "")
    status, checks = eligibility(job, c, signals)
    score, detail = rules_score(job, c, signals)
    return status, checks, score, detail
