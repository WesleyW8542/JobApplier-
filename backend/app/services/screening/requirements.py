"""Read a posting's requirements without AI.

Postings are untrusted text: they are only pattern-matched. Each finding keeps the
sentence it came from (an excerpt) and whether it sat under a *required* or *preferred*
heading, because a preferred PhD must never reject an undergraduate. Patterns are tuned to
miss rather than misfire: an unclear requirement is left for the relevance score and the
user, never turned into a rejection.
"""

import re
from dataclasses import dataclass, field

EXCERPT = 240

# ---- sections ------------------------------------------------------------------------------

_REQUIRED_HEAD = re.compile(
    r"^\W*(minimum|basic|required|must[- ]have|mandatory)\b.{0,30}(qualifications?|"
    r"requirements?|skills)|^\W*(requirements|qualifications|what you(?:'|’)?ll need|"
    r"what you need|what we(?:'|’)re looking for|who you are|you (?:have|bring|must have)|"
    r"about you|eligibility)\W*$",
    re.IGNORECASE,
)
_PREFERRED_HEAD = re.compile(
    r"^\W*(preferred|desired|bonus|nice[- ]to[- ]have|pluses|additional|ideal)\b.{0,40}$|"
    r"(nice to have|bonus points|preferred qualifications|it(?:'|’)s a plus)\W*$",
    re.IGNORECASE,
)
_PREFERRED_INLINE = re.compile(
    r"\b(preferred|a plus|is a plus|nice to have|bonus|ideally|desired|not required)\b",
    re.IGNORECASE,
)


@dataclass
class Sentence:
    text: str
    section: str  # required | preferred | body

    @property
    def preferred(self) -> bool:
        return self.section == "preferred" or bool(_PREFERRED_INLINE.search(self.text))


def sentences(title: str, description: str) -> list[Sentence]:
    """Split a posting into sentences tagged with the section they sit in."""
    out = [Sentence(title, "required")]  # the title states the role itself
    section = "body"
    for line in description.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        if len(line) <= 70 and _PREFERRED_HEAD.search(line):
            section = "preferred"
            continue
        if len(line) <= 70 and _REQUIRED_HEAD.search(line):
            section = "required"
            continue
        for part in re.split(r"(?<=[.;!?])\s+(?=[A-Z0-9])", line):
            if part:
                out.append(Sentence(part, section))
    return out


def _excerpt(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= EXCERPT else text[: EXCERPT - 1] + "…"


# ---- degree level ----------------------------------------------------------------------------

_PHD = re.compile(
    r"\bph\.?\s?d\b|\bdoctoral (?:student|candidate|program|degree|researcher)|\bdoctorate\b|"
    r"\bpost-?doc(?:toral)?\b",
    re.IGNORECASE,
)
_MASTERS = re.compile(
    r"\bmaster(?:'|’)?s\b|\bm\.?s\.?\s*/\s*ph\.?\s?d\b|\bmsc\b|\bgraduate students?\b|"
    r"\b(?:pursuing|enrolled in)\s+(?:an?\s+)?(?:advanced|graduate)\s+degree",
    re.IGNORECASE,
)
_UNDERGRAD = re.compile(
    r"\bbachelor(?:'|’)?s?\b|\bundergrad(?:uate)?s?\b|\bb\.?s\.?\s*(?:/|,|or)|\bb\.?a\.?\s*/|"
    r"\bb\.?s\.?\s+(?:degree|in)\b|\bbs\b|\bba/bs\b|\bassociate(?:'|’)?s degree\b|"
    r"\b(?:sophomore|junior|rising senior|freshman|first[- ]year)s?\b",
    re.IGNORECASE,
)
# Words that make "master" something else: "master data", "scrum master".
_NOT_MASTERS = re.compile(
    r"\bmaster data\b|\bscrum master\b|\bmaster(?:'|’)?s? of ceremonies\b", re.I
)

LEVELS = {"bachelor": 1, "master": 2, "doctorate": 3}


@dataclass
class Finding:
    kind: str
    value: object
    excerpt: str
    preferred: bool = False


@dataclass
class Requirements:
    degree: Finding | None = None  # value: "doctorate" | "master" (minimum level required)
    graduation: Finding | None = None  # value: (earliest (y, m) | None, latest (y, m) | None)
    experience: Finding | None = None  # value: years required
    fields: Finding | None = None  # value: list of accepted majors
    seasons: list[Finding] = field(default_factory=list)  # value: "summer 2027"
    full_time: Finding | None = None
    closed: Finding | None = None
    notes: list[Finding] = field(default_factory=list)  # preferred-only mentions, for display


def _degree(parts: list[Sentence], req: Requirements) -> None:
    accepts_undergrad = any(_UNDERGRAD.search(s.text) and not s.preferred for s in parts)
    for level, pattern in (("doctorate", _PHD), ("master", _MASTERS)):
        hits = [s for s in parts if pattern.search(s.text) and not _NOT_MASTERS.search(s.text)]
        if not hits:
            continue
        required = [s for s in hits if not s.preferred]
        if required and not accepts_undergrad:
            # Both "MS or PhD" mentions resolve to the lowest level that's acceptable.
            masters_ok = level == "doctorate" and any(
                _MASTERS.search(s.text) and not s.preferred for s in parts
            )
            req.degree = Finding(
                "degree", "master" if masters_ok else level, _excerpt(required[0].text)
            )
            return
        req.notes.append(Finding("degree", level, _excerpt(hits[0].text), preferred=True))


# ---- graduation ------------------------------------------------------------------------------

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("jan", "january", "winter"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may", "spring"),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august", "summer"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december", "fall", "autumn"),
        ],
        start=1,
    )
    for m in names
}
_MONTH = r"(?:(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?,?\s+)?"
_DATE = _MONTH + r"(20[2-4]\d)"
_GRAD_CONTEXT = re.compile(
    r"\b(graduat\w*|class of|degree completion|complete (?:your|their) degree)\b", re.I
)
_BETWEEN = re.compile(
    rf"(?:between|from)\s+{_DATE}\s*(?:and|to|through|-|–)\s*{_DATE}", re.IGNORECASE
)
_BY = re.compile(rf"(?:by|before|no later than|prior to)\s+{_DATE}", re.IGNORECASE)
_AFTER = re.compile(rf"(?:after|no earlier than)\s+{_DATE}", re.IGNORECASE)
_YEARS = re.compile(
    rf"(?:graduat\w*|class of|graduation date)[^.;]{{0,40}}?\b(?:in|of|:)?\s*{_DATE}"
    rf"(?:\s*(?:or|and|,|/)\s*{_DATE})?",
    re.IGNORECASE,
)
# "returning to school after the internship": a requirement a later graduate meets.
_RETURNING = re.compile(
    r"\b(returning to (?:school|your studies)|at least one (?:more )?(?:semester|quarter|term|"
    r"year) (?:of school )?remaining)\b",
    re.IGNORECASE,
)


def _ym(month: str | None, year: str, *, end: bool) -> tuple[int, int]:
    if month:
        return int(year), _MONTHS[month.lower().rstrip(".")]
    return int(year), 12 if end else 1


def _graduation(parts: list[Sentence], req: Requirements) -> None:
    for s in parts:
        if s.preferred or not _GRAD_CONTEXT.search(s.text):
            continue
        if m := _BETWEEN.search(s.text):
            window = (_ym(m[1], m[2], end=False), _ym(m[3], m[4], end=True))
        elif m := _BY.search(s.text):
            window = (None, _ym(m[1], m[2], end=True))
        elif m := _AFTER.search(s.text):
            window = (_ym(m[1], m[2], end=False), None)
        elif m := _YEARS.search(s.text):
            first = _ym(m[1], m[2], end=False)
            last = _ym(m[3], m[4], end=True) if m[4] else _ym(m[1], m[2], end=True)
            if not m[4] and m[1]:  # "graduating in May 2027": that month
                last = first
            window = (min(first, last), max(first, last))
        else:
            continue
        req.graduation = Finding("graduation", window, _excerpt(s.text))
        return


# ---- experience, majors, seasons, type, status -----------------------------------------------

_EXPERIENCE = re.compile(
    r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?\+?\s*(?:years?|yrs?)\b(?!\s+(?:old|of age))"
    r"[^.;]{0,40}?\bexperience\b",
    re.IGNORECASE,
)
# Experience a student meets through school counts as no barrier.
_ACADEMIC = re.compile(r"\b(academic|coursework|course work|school|class|project|personal)", re.I)

_FIELDS = re.compile(
    r"\b(?:degree|major(?:ing)?|pursuing|enrolled|studying|study)\b[^.;]{0,25}?\b(?:in|of)\s+"
    r"([^.;:()]{3,160})",
    re.IGNORECASE,
)
# Any of these in the list means a broad set of majors is welcome.
_BROAD = re.compile(
    r"\b(related|equivalent|similar|technical|quantitative|stem|any (?:major|field|discipline)|"
    r"engineering field|other (?:relevant|related))\b",
    re.IGNORECASE,
)

_SEASON = re.compile(
    r"\b(summer|fall|autumn|winter|spring)\s*(?:of\s+)?['’]?(20[2-4]\d|[2-4]\d)\b|"
    r"\b(20[2-4]\d)\s+(summer|fall|autumn|winter|spring)\b",
    re.IGNORECASE,
)
_FULL_TIME = re.compile(
    r"\b(new grad(?:uate)?s?|entry[- ]level|full[- ]time (?:role|position|employee|hire)|"
    r"early career|university grad(?:uate)?|apprentice(?:ship)?)\b",
    re.IGNORECASE,
)
_INTERN = re.compile(r"\b(intern|interns|internship|co-?op|placement|externship)\b", re.I)
_CLOSED = re.compile(
    r"\b(no longer accepting applications|position (?:has been|is) filled|applications? "
    r"(?:are|is) (?:now )?closed|this (?:job|posting|position) (?:is )?(?:no longer|has) "
    r"(?:available|expired|closed))\b",
    re.IGNORECASE,
)


def _season(text: str) -> list[str]:
    found = []
    for m in _SEASON.finditer(text):
        name = (m[1] or m[4]).lower().replace("autumn", "fall")
        year = m[2] or m[3]
        year = year if len(year) == 4 else f"20{year}"
        found.append(f"{name} {year}")
    return found


def read(title: str, description: str) -> Requirements:
    parts = sentences(title, description or "")
    req = Requirements()
    _degree(parts, req)
    _graduation(parts, req)
    for s in parts:
        if req.experience is None and not s.preferred and (m := _EXPERIENCE.search(s.text)):
            if not _ACADEMIC.search(s.text):
                req.experience = Finding("experience", int(m[1]), _excerpt(s.text))
        if req.fields is None and s.section != "preferred" and not s.preferred:
            if (m := _FIELDS.search(s.text)) and not _BROAD.search(m[1]):
                items = [
                    i.strip(" ,")
                    for i in re.split(r",|/|\bor\b|\band\b", m[1], flags=re.IGNORECASE)
                    if i.strip(" ,")
                ]
                if 1 <= len(items) <= 12:
                    req.fields = Finding("fields", items, _excerpt(s.text))
        if req.closed is None and (m := _CLOSED.search(s.text)):
            req.closed = Finding("closed", True, _excerpt(s.text))
    seen: set[str] = set()
    for s in parts[:1] + [p for p in parts[1:] if p.section != "preferred"]:
        for season in _season(s.text):
            if season not in seen:
                seen.add(season)
                req.seasons.append(Finding("season", season, _excerpt(s.text)))
    if _FULL_TIME.search(title) and not _INTERN.search(title):
        req.full_time = Finding("full_time", True, _excerpt(title))
    return req


# ---- countries -------------------------------------------------------------------------------

_FOREIGN = {
    "Canada": r"canada|ontario|british columbia|quebec|alberta|toronto|vancouver|montr[eé]al|"
    r"ottawa|calgary|waterloo,\s*on|mississauga|markham|kitchener|edmonton|winnipeg|"
    r",\s*(?:on|bc|qc|ab)(?:\b|$)",
    "United Kingdom": r"united kingdom|\buk\b|england|scotland|wales|london(?!,\s*(?:on|ky|oh))|"
    r"manchester|cambridge,\s*uk|edinburgh",
    "Ireland": r"ireland|dublin",
    "Germany": r"germany|berlin|munich|m[üu]nchen|hamburg|frankfurt",
    "France": r"france|paris",
    "Netherlands": r"netherlands|amsterdam",
    "Switzerland": r"switzerland|z[üu]rich|geneva",
    "Spain": r"spain|madrid|barcelona",
    "Poland": r"poland|warsaw|krak[oó]w",
    "India": r"india|bangalore|bengaluru|hyderabad|pune|chennai|mumbai|gurgaon|gurugram|noida",
    "China": r"china|beijing|shanghai|shenzhen|hangzhou",
    "Hong Kong": r"hong kong",
    "Taiwan": r"taiwan|taipei",
    "Singapore": r"singapore",
    "Japan": r"japan|tokyo",
    "South Korea": r"korea|seoul",
    "Israel": r"israel|tel aviv",
    "Australia": r"australia|sydney|melbourne",
    "Mexico": r"mexico(?!,\s*(?:ny|mo|me))|guadalajara",
    "Brazil": r"brazil|s[ãa]o paulo",
    "Costa Rica": r"costa rica",
    "Philippines": r"philippines|manila",
    "Vietnam": r"vietnam",
    "Romania": r"romania|bucharest",
    "Czechia": r"czech|prague",
    "Sweden": r"sweden|stockholm",
}
_FOREIGN_RX = {k: re.compile(rf"(?:{v})", re.IGNORECASE) for k, v in _FOREIGN.items()}
_US = re.compile(
    r"united states|\busa\b|\bu\.s\.a?\.?(?!\w)|\bus\b|,\s*(?:a[klzr]|c[aot]|d[ce]|fl|ga|hi|"
    r"i[adln]|k[sy]|la|m[adeinost]|n[cdehjmvy]|o[hkr]|pa|ri|s[cd]|t[nx]|ut|v[at]|w[aivy])"
    r"(?:\b|$)",
    re.IGNORECASE,
)
_ALIASES = {"us": "United States", "usa": "United States", "u.s.": "United States",
            "united states of america": "United States", "uk": "United Kingdom"}  # fmt: skip


def countries_in(location: str) -> set[str]:
    """Countries a location string names. Empty when it names none we know."""
    found = {name for name, rx in _FOREIGN_RX.items() if rx.search(location)}
    us = _US.search(location)
    if us or _us_state(location):
        found.add("United States")
    return found


def _us_state(location: str) -> bool:
    from app.services.discovery.places import US_STATES

    lowered = location.lower()
    return any(re.search(rf"\b{re.escape(n.lower())}\b", lowered) for n in US_STATES)


def country_name(text: str) -> str:
    return _ALIASES.get(text.strip().lower(), text.strip())
