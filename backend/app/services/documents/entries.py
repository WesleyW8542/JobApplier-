"""Work experience, projects and location from resume text: deterministic suggestions.

Resume layouts vary, so this aims for the common ones and leaves the rest to the user:
- "Company - Title, Jun 2026 - Aug 2026" on one line;
- "Company  City, ST" then "Title  Jun 2026 - Aug 2026" (or the other way round);
- "Title | Company | Jun 2026 - Present".
An entry starts at a line holding a date range. Bullets below it are its description.
Everything is a suggestion with its source line; the user reviews before anything is saved.
"""

import re

from pydantic import BaseModel, Field

from app.services.documents.skills import SKILLS

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_SEASON = r"(?:spring|summer|fall|autumn|winter)"
_DATE = rf"(?:{_MONTH}\s+\d{{4}}|{_SEASON}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|\d{{4}})"
RANGE_RE = re.compile(
    rf"\(?\b({_DATE})\s*(?:-|–|—|to)\s*({_DATE}|present|current|now|ongoing)\b\)?", re.I
)
# One dated term ("Data Intern | Example Co | Summer 2025"), only on a line naming a role.
SINGLE_RE = re.compile(rf"\b({_MONTH}\s+\d{{4}}|{_SEASON}\s+\d{{4}})\b", re.I)
BULLET_RE = re.compile(r"^[•\-*▪◦●‣⁃–·➢►✓]\s*")
_STATES = (
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH "
    "NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
).split()
LOCATION_RE = re.compile(
    r"\b(?:[A-Z][a-zA-Z.'-]+(?:\s[A-Z][a-zA-Z.'-]+){0,2}),\s?(?:" + "|".join(_STATES) + r")\b"
    r"|\bRemote\b"
)
TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|engineer(?:ing)?|developer|analyst|assistant|research(?:er)?|"
    r"scientist|manager|lead|associate|fellow|consultant|designer|tutor|teaching|"
    r"specialist|coordinator|president|officer|director|technician|administrator|"
    r"volunteer|founder|co-founder|mentor|instructor|representative|programmer|architect|"
    r"co-?op|apprentice|ta)\b",
    re.I,
)
URL_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:github\.com|gitlab\.com)/[\w.-]+(?:/[\w.-]+)?|https?://\S+"
)
_SPLIT = re.compile(r"\s+[|•·–—-]\s+|\s{2,}|\t|\s*\|\s*|,\s+(?=[A-Z])|\s+at\s+")
_MONTHS = {
    m: i
    for i, m in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}
_SEASONS = {"spring": 1, "summer": 6, "fall": 9, "autumn": 9, "winter": 12}
MAX_ENTRIES = 10


class ExperienceSuggestion(BaseModel):
    company: str = ""
    title: str = ""
    location: str | None = None
    start_date: str | None = None  # YYYY-MM, only when a month or season is stated
    end_date: str | None = None
    description: str | None = None
    source: str


class ProjectSuggestion(BaseModel):
    name: str
    url: str | None = None
    technologies: list[str] = Field(default_factory=list)
    description: str | None = None
    source: str


def year_month(text: str) -> str | None:
    """'Jun 2026' / '06/2026' / 'Summer 2026' -> '2026-06'. A bare year has no month: None."""
    value = text.strip().lower().rstrip(".")
    if m := re.fullmatch(rf"({_MONTH})\s+(\d{{4}})", value):
        return f"{m.group(2)}-{_MONTHS[m.group(1)[:3]]:02d}"
    if m := re.fullmatch(rf"({_SEASON})\s+(\d{{4}})", value):
        return f"{m.group(2)}-{_SEASONS[m.group(1)]:02d}"
    if m := re.fullmatch(r"(\d{1,2})/(\d{4})", value):
        if 1 <= int(m.group(1)) <= 12:
            return f"{m.group(2)}-{int(m.group(1)):02d}"
    return None


def is_bullet(line: str) -> bool:
    return bool(BULLET_RE.match(line))


def _headerish(line: str) -> bool:
    return not is_bullet(line) and len(line) <= 90 and not line.rstrip().endswith(".")


def _describe(lines: list[str]) -> str | None:
    """Bullets become "- " lines; wrapped continuation lines join the bullet above."""
    items: list[str] = []
    for line in lines:
        if is_bullet(line) or not items:
            items.append(BULLET_RE.sub("", line).strip())
        else:
            items[-1] = f"{items[-1]} {line.strip()}"
    text = "\n".join(f"- {i}" for i in items if i)
    return text[:5000] or None


def _skills_in(text: str) -> list[str]:
    low = text.lower()
    found = []
    for canonical, aliases in SKILLS.items():
        if any(re.search(rf"(?<![\w+#.]){re.escape(a)}(?![\w+#])", low) for a in aliases):
            found.append(canonical)
    return found


def location(lines: list[str]) -> tuple[str, str] | None:
    """(value, source) for a 'City, ST' in the resume header."""
    for line in lines[:3]:
        if m := LOCATION_RE.search(line):
            if m.group(0) != "Remote":
                return m.group(0), line
    return None


def _dates(line: str) -> tuple[str, str | None, str | None] | None:
    """(matched text, start, end) when the line is an entry's dated header line."""
    if is_bullet(line):
        return None
    if m := RANGE_RE.search(line):
        return m.group(0), year_month(m.group(1)), year_month(m.group(2))
    if (m := SINGLE_RE.search(line)) and _headerish(line) and TITLE_RE.search(line):
        when = year_month(m.group(1))
        return m.group(0), when, when
    return None


def experiences(lines: list[str]) -> list[ExperienceSuggestion]:
    entries: list[tuple[list[str], list[str], tuple[str, str | None, str | None], str]] = []
    pending: list[str] = []  # lines seen since the last date line
    for line in lines:
        m = _dates(line)
        if m:
            header = [line]
            # A short line just above ("Company  City, ST") belongs to this entry.
            if pending and _headerish(pending[-1]) and not _dates(pending[-1]):
                header.insert(0, pending.pop())
            if entries:
                entries[-1][1].extend(pending)
            pending = []
            entries.append((header, [], m, line))
        else:
            pending.append(line)
    if entries:
        entries[-1][1].extend(pending)

    results = []
    for header, body, m, source in entries[:MAX_ENTRIES]:
        # A title-only line right under the date line ("Software Intern  Austin, TX").
        if body and _headerish(body[0]) and len(header) == 1 and TITLE_RE.search(body[0]):
            header.append(body.pop(0))
        text = "  ".join(h.replace(m[0], "  ") if h == source else h for h in header)
        where = None
        if loc := LOCATION_RE.search(text):
            where = loc.group(0)
            text = text.replace(where, "  ")
        parts = [p.strip(" ,()|") for p in _SPLIT.split(text)]
        parts = [p for p in parts if p and not RANGE_RE.fullmatch(p)]
        title = next((p for p in parts if TITLE_RE.search(p)), "")
        company = next((p for p in parts if p != title), "")
        results.append(
            ExperienceSuggestion(
                company=company[:200],
                title=title[:200],
                location=where,
                start_date=m[1],
                end_date=m[2],
                description=_describe(body),
                source=source[:300],
            )
        )
    return results


def projects(lines: list[str]) -> list[ProjectSuggestion]:
    has_bullets = any(is_bullet(ln) for ln in lines)
    entries: list[tuple[str, list[str]]] = []
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        starts = _headerish(line) and (
            is_bullet(nxt) or "|" in line or bool(RANGE_RE.search(line)) or not has_bullets
        )
        if starts and not (not has_bullets and entries and not entries[-1][1]):
            entries.append((line, []))
        elif entries:
            entries[-1][1].append(line)

    results = []
    for header, body in entries[:MAX_ENTRIES]:
        clean = RANGE_RE.sub(" ", header)
        name = re.split(r"\s+[|–—-]\s+|\s*\|\s*|:\s+|\s{2,}|\s+\(", clean)[0].strip(" ,()")
        if not name:
            continue
        url_match = URL_RE.search(" ".join([header, *body]))
        url = None
        if url_match:
            url = url_match.group(0).rstrip(".,)")
            url = url if url.lower().startswith("http") else f"https://{url}"
        tech_lines = [header] + [
            b for b in body if re.match(r"^\W*(tech|technologies|built with|stack)\b", b, re.I)
        ]
        results.append(
            ProjectSuggestion(
                name=name[:200],
                url=url[:500] if url else None,
                technologies=_skills_in(" ".join(tech_lines))[:30],
                description=_describe(body),
                source=header[:300],
            )
        )
    return results
