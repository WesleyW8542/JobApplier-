"""Deterministic reading of recruitment mail: category, deadlines, scam signals, company.

No AI is involved: messages are untrusted input and rules are predictable, free and easy to
test (D30). Precedence matters, because a rejection usually thanks you for applying and
mentions your interview: offer > rejection > interview > assessment > action > received.
"""

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

CATEGORIES = (
    "offer",
    "rejection",
    "interview",
    "assessment",
    "action_required",
    "application_received",
)
STATUS_FOR = {
    "application_received": "applied",
    "assessment": "assessment",
    "interview": "interview",
    "offer": "offer",
    "rejection": "rejected",
}
URGENT = {"interview", "assessment", "offer", "action_required"}


def _rx(*patterns: str) -> list[re.Pattern[str]]:
    return [re.compile(p, re.IGNORECASE) for p in patterns]


RULES: dict[str, list[re.Pattern[str]]] = {
    "offer": _rx(
        r"\boffer letter\b",
        r"\bjob offer\b",
        r"\boffer of employment\b",
        r"\b(extend|extending|pleased to offer) (you )?(an |a formal |the )?offer\b",
        r"\bverbal offer\b",
    ),
    "rejection": _rx(
        r"\bnot (be )?(moving|move|proceed|proceeding) forward\b",
        r"\b(decided|chosen|chose) to (pursue|move forward with|proceed with) other candidates\b",
        r"\bmove forward with other candidates\b",
        r"\bno longer (being )?consider",
        r"\bwill not be (proceeding|progressing|moving)\b",
        r"\bregret to inform\b",
        r"\bposition has (now )?been filled\b",
        r"\bunable to offer you\b",
        r"\bnot (been )?selected\b",
    ),
    "interview": _rx(
        r"\binterview (invitation|invite|request|availability|schedul\w*|confirmation)\b",
        r"\b(invite|invited|inviting) you (to|for) (an? )?(\w+ )?interview\b",
        r"\bschedule (an? |your )?(\w+ )?(interview|phone screen|call)\b",
        r"\b(phone|video|technical|onsite|on-site|final[- ]round) (screen|interview)\b",
        r"\bnext round\b",
    ),
    "assessment": _rx(
        r"\b(online|coding|technical|skills?) (assessment|challenge|test|exercise)\b",
        r"\btake[- ]home (assignment|project|exercise|challenge)\b",
        r"\b(hackerrank|codility|codesignal|hirevue|karat|testgorilla)\b",
    ),
    "action_required": _rx(
        r"\baction (required|needed)\b",
        r"\bcomplete your (application|profile|candidate profile)\b",
        r"\b(submit|upload|provide|send) (your |the |an? |additional )?"
        r"(transcript|documents?|references?|portfolio|work samples?|availability)\b",
        r"\b(incomplete|unfinished) application\b",
    ),
    "application_received": _rx(
        r"\b(thank you|thanks) for (applying|your application|submitting your application)\b",
        r"\bapplication (has been |was )?(received|submitted)\b",
        r"\bwe('ve| have) received your application\b",
        r"\breceived your application\b",
    ),
}
VERIFICATION = re.compile(
    r"\b(verification|security|one[- ]time|confirmation) code\b|\bverify your email\b", re.I
)

# --- scam signals ---------------------------------------------------------------------
SCAM_RULES = {
    "payment_request": _rx(
        r"\bgift cards?\b",
        r"\bwire transfer\b",
        r"\bwestern union\b",
        r"\b(bitcoin|crypto(currency)?)\b",
        r"\b(pay|send) (a |the |an )?(\w+ )?(fee|deposit)\b",
        r"\b(purchase|buy) (your |the )?(own )?(equipment|laptop|software)\b",
        r"\b(deposit|cash) (the |this )?check\b",
    ),
    "sensitive_data_request": _rx(
        r"\b(social security|ssn)\b",
        r"\b(bank|checking) account (number|details)\b",
        r"\brouting number\b",
        r"\b(credit|debit) card (number|details)\b",
        r"\b(passport|driver'?s licen[cs]e) (number|copy|scan)\b",
    ),
    "credential_request": _rx(
        r"\b(send|reply with|provide|confirm|share) (us )?your (current )?"
        r"(password|passcode|login)\b",
    ),
    "chat_app_interview": _rx(
        r"\b(telegram|whatsapp|signal app|google hangouts|wire app)\b",
    ),
}
FREEMAIL = {
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "aol.com",
    "icloud.com",
    "me.com",
    "proton.me",
    "protonmail.com",
    "gmx.com",
    "mail.com",
}
ATS_DOMAINS = (
    "greenhouse.io",
    "greenhouse-mail.io",
    "lever.co",
    "ashbyhq.com",
    "myworkday.com",
    "myworkdayjobs.com",
    "icims.com",
    "smartrecruiters.com",
    "jobvite.com",
    "workablemail.com",
    "workable.com",
    "successfactors.com",
    "taleo.net",
    "bamboohr.com",
)

# --- deadlines -------------------------------------------------------------------------
MONTHS = {
    m: i + 1
    for i, names in enumerate(
        [
            ("jan", "january"),
            ("feb", "february"),
            ("mar", "march"),
            ("apr", "april"),
            ("may",),
            ("jun", "june"),
            ("jul", "july"),
            ("aug", "august"),
            ("sep", "sept", "september"),
            ("oct", "october"),
            ("nov", "november"),
            ("dec", "december"),
        ]
    )
    for m in names
}
_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
DATE_PATTERNS = [
    ("mdy", re.compile(rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)),
    (
        "dmy",
        re.compile(
            rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}(?:,?\s+(\d{{4}}))?\b", re.I
        ),
    ),
    ("iso", re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")),
    ("us", re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")),
]
DEADLINE_WORDS = re.compile(
    r"\b(by|before|deadline|due|expires?|expiring|no later than|until|complete within|"
    r"respond within|closes?)\b",
    re.I,
)
WITHIN = re.compile(r"\b(?:within|in the next)\s+(\d{1,2})\s+(days?|hours?)\b", re.I)
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ‪-‮⁦-⁩]+")


def clean(text: str | None, limit: int) -> str:
    flat = " ".join(_CONTROL.sub(" ", text or "").split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


@dataclass
class Reading:
    category: str
    confidence: float
    deadlines: list[dict[str, str]] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    suspicious: bool = False


def categorize(subject: str, body: str) -> tuple[str, float] | None:
    if VERIFICATION.search(subject) or VERIFICATION.search(body[:500]):
        return None  # verification mail belongs to the portal flow (M12), not the inbox
    head = body[:6000]
    for category in CATEGORIES:
        if any(rule.search(subject) for rule in RULES[category]):
            return category, 0.9
        if any(rule.search(head) for rule in RULES[category]):
            return category, 0.75
    return None


def _resolve(year: int | None, month: int, day: int, received: date) -> date | None:
    try:
        found = date(year or received.year, month, day)
    except ValueError:
        return None
    if year is None and found < received - timedelta(days=1):
        try:
            found = date(received.year + 1, month, day)
        except ValueError:
            return None
    return found


def _month(token: str) -> int:
    key = token.lower().rstrip(".")
    return MONTHS.get(key) or MONTHS[key[:3]]


def _dates_in(text: str, received: date) -> list[date]:
    found = []
    for kind, pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            g = m.groups()
            if kind == "mdy":
                d = _resolve(int(g[2]) if g[2] else None, _month(g[0]), int(g[1]), received)
            elif kind == "dmy":
                d = _resolve(int(g[2]) if g[2] else None, _month(g[1]), int(g[0]), received)
            elif kind == "iso":
                d = _resolve(int(g[0]), int(g[1]), int(g[2]), received)
            else:
                d = _resolve(int(g[2]), int(g[0]), int(g[1]), received)
            if d:
                found.append(d)
    return found


def deadlines(text: str, received_at: datetime) -> list[dict[str, str]]:
    """Dates that sit next to a deadline word, within the next six months."""
    received = received_at.date()
    results: dict[str, str] = {}
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text[:10000]):
        if not DEADLINE_WORDS.search(sentence) and not WITHIN.search(sentence):
            continue
        candidates = _dates_in(sentence, received)
        for m in WITHIN.finditer(sentence):
            n, unit = int(m.group(1)), m.group(2).lower()
            delta = timedelta(days=n) if unit.startswith("day") else timedelta(hours=n)
            candidates.append((received_at + delta).date())
        for d in candidates:
            if received - timedelta(days=1) <= d <= received + timedelta(days=180):
                results.setdefault(d.isoformat(), clean(sentence, 140))
    return [{"date": k, "context": v} for k, v in sorted(results.items())][:5]


def scam_flags(
    sender_domain: str, category: str, subject: str, body: str
) -> tuple[list[str], bool]:
    text = f"{subject}\n{body[:10000]}"
    flags = [name for name, rules in SCAM_RULES.items() if any(r.search(text) for r in rules)]
    personal = sender_domain in FREEMAIL
    if personal:
        flags.append("personal_email_sender")
    suspicious = any(f != "personal_email_sender" for f in flags) or (
        personal and category in {"offer", "interview"}
    )
    return flags, suspicious


def read(sender_domain: str, subject: str, body: str, received_at: datetime) -> Reading | None:
    found = categorize(subject, body)
    if found is None:
        return None
    category, confidence = found
    flags, suspicious = scam_flags(sender_domain, category, subject, body)
    return Reading(
        category=category,
        confidence=confidence,
        deadlines=deadlines(f"{subject}\n{body}", received_at),
        flags=flags,
        suspicious=suspicious,
    )


# --- company and application matching --------------------------------------------------
_SUFFIX = re.compile(
    r"\b(inc|llc|ltd|limited|corp|corporation|co|company|plc|gmbh|group|holdings)\b\.?", re.I
)
_TEAM = re.compile(
    r"\b(recruiting|recruitment|talent( acquisition)?|careers?|hiring( team)?|jobs|hr|people|"
    r"team|university|campus|no[- ]?reply|notifications?)\b|\bvia\b.*$",
    re.I,
)


def normalize_company(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", _SUFFIX.sub(" ", name.casefold())).split())


def sender_company(sender_name: str, sender_domain: str) -> str | None:
    """A best guess for display: the sender's name without 'Recruiting', 'via Greenhouse'…"""
    name = clean(_TEAM.sub(" ", sender_name), 120).strip(" -|·,")
    if name:
        return name
    if sender_domain and sender_domain not in FREEMAIL and not is_ats(sender_domain):
        return sender_domain.split(".")[-2].capitalize() if "." in sender_domain else None
    return None


def is_ats(domain: str) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in ATS_DOMAINS)


@dataclass
class Candidate:
    application_id: object
    company: str
    title: str


def match_application(
    candidates: list[Candidate], sender_name: str, sender_domain: str, subject: str, body: str
) -> Candidate | None:
    """The single application this message is clearly about, or None if unsure."""
    haystack = " " + normalize_company(f"{sender_name} {subject} {body[:4000]}") + " "
    domain_label = sender_domain.split(".")[-2] if sender_domain.count(".") >= 1 else ""
    scored = []
    for c in candidates:
        norm = normalize_company(c.company)
        if len(norm) < 2:
            continue
        score = 0
        if f" {norm} " in haystack:
            score += 2
        elif domain_label and domain_label == norm.replace(" ", ""):
            score += 2
        if score and normalize_company(c.title) and f" {normalize_company(c.title)} " in haystack:
            score += 1
        if score:
            scored.append((score, c))
    if not scored:
        return None
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None  # two applications at the same company and no title to tell them apart
    return scored[0][1]
