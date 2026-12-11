"""Deterministic extraction of profile suggestions from resume or transcript text.

No AI here: resume text never leaves the machine for this. Everything is a *suggestion*
with the source line it came from; nothing reaches the profile until the user reviews it.
Work experience and projects use layout heuristics (entries.py) that cover common resume
formats; the user fixes or unticks anything they get wrong.
"""

import re
from typing import Any

from pydantic import BaseModel, Field

from app.services.documents import entries
from app.services.documents.entries import ExperienceSuggestion, ProjectSuggestion
from app.services.documents.skills import SECTION_ONLY, SKILLS


class Suggestion(BaseModel):
    value: str
    source: str  # the line it was found on, shown to the user


class EducationSuggestion(BaseModel):
    school: str
    degree: str | None = None
    field_of_study: str | None = None
    end_date: str | None = None  # YYYY-MM, only when a month is stated
    gpa: str | None = None
    source: str


class ExtractionResult(BaseModel):
    full_name: Suggestion | None = None
    email: Suggestion | None = None
    phone: Suggestion | None = None
    linkedin_url: Suggestion | None = None
    github_url: Suggestion | None = None
    website_url: Suggestion | None = None
    location: Suggestion | None = None
    skills: list[str] = Field(default_factory=list)
    education: list[EducationSuggestion] = Field(default_factory=list)
    experiences: list[ExperienceSuggestion] = Field(default_factory=list)
    projects: list[ProjectSuggestion] = Field(default_factory=list)
    gpa: Suggestion | None = None
    warnings: list[str] = Field(default_factory=list)


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?:/[^\s|,;]*)?", re.I
)
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[A-Za-z0-9_-]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9-]+/?(?=[\s|,;]|$)", re.I)
GPA_RE = re.compile(
    r"\b(?:cumulative\s+|overall\s+|major\s+)?gpa\b[:\s]*([0-4]\.\d{1,2})(?:\s*/\s*([0-9]\.\d{1,2}))?",
    re.I,
)
MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"],
        start=1,
    )
}
MONTH_YEAR_RE = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(20\d{2}|19\d{2})\b", re.I
)
SCHOOL_RE = re.compile(r"\b(university|college|institute|polytechnic|academy|school of)\b", re.I)
DEGREE_RE = re.compile(
    r"\b(bachelor(?:'s)?(?: of [a-z]+)?|master(?:'s)?(?: of [a-z]+)?|"
    r"associate(?:'s)?(?: of [a-z]+)?|ph\.?\s?d\.?|"
    r"b\.\s?s\.?|b\.\s?a\.?|m\.\s?s\.?|m\.\s?a\.?|"
    r"bs|ba|ms|ma|bsc|msc|meng|beng|mba)(?![a-z])"
    # Optional "in/of <field>", which must end at punctuation, a date or a keyword.
    r"(?:\s+(?:in|of)\s+([A-Za-z&\s]+?)(?=$|[,|•\-–—(]|\s{2}|\s(?:expected|anticipated|graduat)|\s\d))?",
    re.I,
)
SECTION_HEADERS = {
    "education": re.compile(r"^(education|academic background|academics)\b", re.I),
    "skills": re.compile(
        r"^(technical skills|skills|technologies|tech stack|languages\s*(&|and)\s*tools)\b", re.I
    ),
    "experience": re.compile(
        r"^(experience|work experience|professional experience|relevant experience|"
        r"employment|work history)\b",
        re.I,
    ),
    "projects": re.compile(
        r"^(projects|personal projects|academic projects|selected projects|technical projects)\b",
        re.I,
    ),
    "other": re.compile(
        r"^(leadership|activities|awards|honors|certifications|publications|volunteer|"
        r"interests|references|coursework|relevant coursework)\b",
        re.I,
    ),
}
NAME_RE = re.compile(r"^[A-Z][a-zA-Z'’\-]+(?:\s+[A-Z][a-zA-Z'’\-.]*){1,3}$")


def _sections(lines: list[str]) -> dict[int, str]:
    """Map line index -> section name, based on header lines."""
    current, out = "header", {}
    for i, line in enumerate(lines):
        stripped = line.strip(" :•-").strip()
        if len(stripped) <= 40:
            for name, rx in SECTION_HEADERS.items():
                if rx.match(stripped):
                    current = name
                    break
        out[i] = current
    return out


def _is_header(line: str) -> bool:
    stripped = line.strip(" :•-").strip()
    return len(stripped) <= 40 and any(rx.match(stripped) for rx in SECTION_HEADERS.values())


def _first(rx: re.Pattern[str], lines: list[str]) -> Suggestion | None:
    for line in lines:
        if m := rx.search(line):
            return Suggestion(value=m.group(0).strip(), source=line)
    return None


def _normalize_url(url: str) -> str:
    url = url.rstrip("/.,")
    return url if url.lower().startswith(("http://", "https://")) else f"https://{url}"


def _skills(lines: list[str], sections: dict[int, str]) -> list[str]:
    found: list[str] = []
    skill_text = " \n ".join(lines).lower()
    section_text = " \n ".join(ln for i, ln in enumerate(lines) if sections[i] == "skills").lower()

    def match(table: dict[str, list[str]], text: str) -> None:
        for canonical, aliases in table.items():
            if canonical in found:
                continue
            for alias in aliases:
                # Boundaries that work for names containing + # . / characters.
                if re.search(rf"(?<![\w+#.]){re.escape(alias)}(?![\w+#])", text):
                    found.append(canonical)
                    break

    match(SKILLS, skill_text)
    match(SECTION_ONLY, section_text)
    return found


def _end_date(text: str) -> str | None:
    matches = MONTH_YEAR_RE.findall(text)
    if not matches:
        return None
    month, year = matches[-1]  # last date in the block = end / expected graduation
    return f"{year}-{MONTHS[month[:3].lower()]:02d}"


def _education(lines: list[str], sections: dict[int, str]) -> list[EducationSuggestion]:
    edu_idx = [i for i in range(len(lines)) if sections[i] == "education"]
    pool = edu_idx or list(range(len(lines)))  # transcripts often have no section headers
    results: list[EducationSuggestion] = []
    for i in pool:
        line = lines[i]
        m = SCHOOL_RE.search(line)
        if not m:
            continue
        # The school name is the line segment containing the keyword.
        school = next(
            seg.strip()
            for seg in re.split(r"\s[|•–—-]\s|,\s(?=[A-Z][a-z]+,?\s[A-Z]{2}\b)|\t", line)
            if SCHOOL_RE.search(seg)
        )
        school = re.sub(r"\s+(19|20)\d{2}.*$", "", school).strip(" ,")
        if any(r.school.lower() == school.lower() for r in results):
            continue
        block = " ".join(lines[i : i + 4])  # the school line and the few lines under it
        degree = field = None
        if d := DEGREE_RE.search(block):
            degree = d.group(1).strip()
            field = d.group(2).strip(" ,") if d.group(2) else None
        gpa = None
        if g := GPA_RE.search(block):
            gpa = g.group(1) + (f"/{g.group(2)}" if g.group(2) else "")
        results.append(
            EducationSuggestion(
                school=school[:200],
                degree=degree,
                field_of_study=field,
                end_date=_end_date(block),
                gpa=gpa,
                source=line,
            )
        )
    return results[:5]


def _full_name(lines: list[str]) -> Suggestion | None:
    for line in lines[:5]:
        candidate = line.strip()
        if NAME_RE.match(candidate) and not SCHOOL_RE.search(candidate) and "@" not in candidate:
            return Suggestion(value=candidate, source=line)
    return None


def extract(text: str, kind: str) -> ExtractionResult:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    result = ExtractionResult()
    if not lines:
        result.warnings.append(
            "No text could be read. If this is a scanned image, upload a text-based PDF."
        )
        return result
    sections = _sections(lines)

    if kind in ("resume", "cover_letter"):
        result.full_name = _full_name(lines)
        result.email = _first(EMAIL_RE, lines)
        result.phone = _first(PHONE_RE, lines)
        if li := _first(LINKEDIN_RE, lines):
            result.linkedin_url = Suggestion(value=_normalize_url(li.value), source=li.source)
        if gh := _first(GITHUB_RE, lines):
            result.github_url = Suggestion(value=_normalize_url(gh.value), source=gh.source)
        result.website_url = _website(lines)
        result.skills = _skills(lines, sections)
        if found := entries.location(lines):
            result.location = Suggestion(value=found[0], source=found[1])
        headers = {i for i, ln in enumerate(lines) if _is_header(ln)}
        for name, parse, target in (
            ("experience", entries.experiences, result.experiences),
            ("projects", entries.projects, result.projects),
        ):
            block = [ln for i, ln in enumerate(lines) if sections[i] == name and i not in headers]
            target.extend(parse(block))

    if kind in ("resume", "transcript"):
        result.education = _education(lines, sections)

    if kind == "transcript":
        for line in lines:
            if m := GPA_RE.search(line):
                value = m.group(1) + (f"/{m.group(2)}" if m.group(2) else "")
                result.gpa = Suggestion(value=value, source=line)
                break
    return result


WEBSITE_TLDS = {
    "com",
    "org",
    "net",
    "io",
    "dev",
    "me",
    "ai",
    "app",
    "co",
    "xyz",
    "tech",
    "site",
    "page",
    "info",
    "us",
    "ca",
    "uk",
    "edu",
    "blog",
    "design",
    "portfolio",
}


def _website(lines: list[str]) -> Suggestion | None:
    """A personal site in the header: not LinkedIn/GitHub/an email domain, with a real TLD."""
    for line in lines[:8]:
        for m in URL_RE.finditer(line):
            url = m.group(0).rstrip("/.,")
            low = url.lower()
            if "linkedin.com" in low or "github.com" in low:
                continue
            if m.start() > 0 and line[m.start() - 1] == "@":  # domain of an email address
                continue
            host = re.sub(r"^https?://", "", low).split("/")[0]
            if host.rsplit(".", 1)[-1] not in WEBSITE_TLDS:  # rejects "B.S", "Node.js"
                continue
            return Suggestion(value=_normalize_url(url), source=line)
    return None


def as_dict(result: ExtractionResult) -> dict[str, Any]:
    return result.model_dump(mode="json")
