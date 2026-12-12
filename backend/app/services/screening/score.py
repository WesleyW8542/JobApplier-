"""Relevance 0–100: how well an internship fits the user's career interests (M19).

Deterministic and cheap, so every eligible role gets a score without an AI call. Borderline
roles can be re-scored by AI later (``automation.tasks.judge_relevance``). The score never
overrides eligibility: a role that fails a mandatory requirement is rejected whatever it
scores.

Points:
  title fits an interest ............ 40   (a generic technical title: 15)
  posting describes an interest ..... 20   (7 per interest area, up to 20)
  concrete coding in the posting .... 25   (5 per distinct signal)
  the user's own skills mentioned ... 10   (5 per skill)
  an internship or co-op ............  5
  minus: a non-software field (−35), a hardware title with little coding (−25)

A title that names one of the user's interests scores at least 78 unless a penalty applies.
A posting whose text couldn't be fetched is scored from its title alone, capped below the
apply band unless the title itself names one of the user's interests.
"""

import re
from dataclasses import dataclass

from app.services.matching import relevance as rel

DEFAULT_INTERESTS = [
    "Software Engineering",
    "Backend Engineering",
    "Full Stack Development",
    "Artificial Intelligence",
    "Applied AI",
]

# Interest areas and how postings word them.
AREAS: dict[str, str] = {
    "software": r"software (?:engineer|develop|engineering)|\bswe\b|\bsde\b|developer|programmer|"
    r"embedded software|firmware engineer",
    "backend": r"back[- ]?end|server[- ]side|distributed systems|microservices|\bapis?\b",
    "fullstack": r"full[- ]?stack",
    "frontend": r"front[- ]?end|web (?:develop|engineer|application)|\bui engineer",
    "ai": r"machine learning|\bml\b|artificial intelligence|\bai\b|deep learning|\bllms?\b|"
    r"\bnlp\b|computer vision|generative|applied scientist",
    "data": r"data engineer|data platform|data infrastructure|\betl\b|data pipelines?",
    "mobile": r"\bios\b|android|mobile",
    "platform": r"platform|infrastructure|cloud|devops|site reliability|\bsre\b",
    "security": r"security engineer|application security|cybersecurity",
}
_AREA_RX = {k: re.compile(v, re.IGNORECASE) for k, v in AREAS.items()}
# Which areas an interest the user typed stands for.
_INTEREST_AREAS = [
    (re.compile(r"back[- ]?end", re.I), ("backend", "software")),
    (re.compile(r"full", re.I), ("fullstack", "frontend", "backend", "software")),
    (re.compile(r"front[- ]?end|web", re.I), ("frontend", "fullstack")),
    (re.compile(r"\bai\b|artificial|machine|\bml\b|deep learning|llm", re.I), ("ai",)),
    (re.compile(r"data", re.I), ("data",)),
    (re.compile(r"mobile|ios|android", re.I), ("mobile",)),
    (re.compile(r"platform|infra|cloud|devops|reliability", re.I), ("platform",)),
    (re.compile(r"security", re.I), ("security",)),
    (re.compile(r"software|swe|developer|engineering", re.I), ("software",)),
]
_TECH_TITLE = re.compile(
    r"\b(engineer\w*|develop\w*|programm\w*|technolog\w*|technical|computer|research|"
    r"scien\w*|analytics|automation|it)\b",
    re.IGNORECASE,
)
_INTERN = re.compile(r"\b(intern|interns|internship|co-?op)\b", re.IGNORECASE)

TITLE_ONLY_CAP = 70  # below the default apply threshold unless the title names an interest
STRONG_TITLE_FLOOR = 78


def areas_for(interests: list[str]) -> set[str]:
    chosen: set[str] = set()
    for interest in interests or DEFAULT_INTERESTS:
        for rx, areas in _INTEREST_AREAS:
            if rx.search(interest):
                chosen.update(areas)
                break
    return chosen or {"software"}


@dataclass(frozen=True)
class Score:
    value: int
    reason: str


def score(title: str, description: str, *, interests: list[str], skills: list[str]) -> Score:
    wanted = areas_for(interests)
    body = description or ""
    title_areas = {a for a in wanted if _AREA_RX[a].search(title)}
    body_areas = {a for a in wanted if _AREA_RX[a].search(body)}
    code = {m.lower() for m in rel._CODE.findall(f"{title}\n{body}")}
    mine = [
        s for s in skills if len(s) > 1 and re.search(rf"(?<!\w){re.escape(s)}(?!\w)", body, re.I)
    ]

    points = 40 if title_areas else 15 if _TECH_TITLE.search(title) else 0
    points += min(20, 7 * len(body_areas))
    points += min(25, 5 * len(code))
    points += min(10, 5 * len(mine))
    points += 5 if _INTERN.search(title) else 0
    notes = []
    if title_areas:
        notes.append("title fits " + ", ".join(sorted(title_areas)))
    if code:
        notes.append(f"{len(code)} coding signals")
    if mine:
        notes.append("mentions your " + ", ".join(mine[:3]))
    penalized = False
    if rel._NOT_SOFTWARE.search(title) and len(code) < 4:
        points, penalized = points - 35, True
        notes.append("non-software field")
    if rel.hardware_title(title) and len(code) < 5:
        points, penalized = points - 25, True
        notes.append("hardware role with little coding")
    if not body.strip():
        # Title only: strong titles still qualify, everything else waits for review.
        points = 80 if title_areas and not penalized else min(points + 20, TITLE_ONLY_CAP)
        notes.append("title only")
    elif title_areas and not penalized:
        # A title naming one of the user's interests is in their field even when the
        # posting is short; the posting then only adds to it (or fails eligibility).
        points = max(points, STRONG_TITLE_FLOOR)
    value = max(0, min(100, points))
    return Score(value, ("Checked by rules: " + "; ".join(notes) + ".")[:300])


def band(value: int, apply_min: int, review_min: int) -> str:
    if value >= apply_min:
        return "relevant"
    if value >= review_min:
        return "review"
    return "not_relevant"
