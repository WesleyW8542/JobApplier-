"""Deterministic reading of a job posting and of the candidate's skills.

Postings are untrusted text: we only pattern-match them, never follow them. Patterns are
deliberately conservative; anything uncertain becomes "review" rather than a hard "fail".
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache

from app.services.documents.skills import SKILLS

# Boundaries that work for names containing + # . / characters.
_LEFT, _RIGHT = r"(?<![\w+#.])", r"(?![\w+#])"


@lru_cache(maxsize=1)
def _skill_patterns() -> list[tuple[str, tuple[str, ...], re.Pattern[str]]]:
    return [
        (
            canonical,
            tuple(aliases),
            re.compile("|".join(f"{_LEFT}{re.escape(a)}{_RIGHT}" for a in aliases)),
        )
        for canonical, aliases in SKILLS.items()
    ]


@lru_cache(maxsize=1)
def _alias_index() -> dict[str, str]:
    index = {}
    for canonical, aliases in SKILLS.items():
        index[canonical.lower()] = canonical
        for alias in aliases:
            index[alias] = canonical
    return index


def canonical_skill(name: str) -> str:
    """Map a user's skill tag to the dictionary name when we know it ("reactjs" -> "React")."""
    cleaned = " ".join(name.split())
    return _alias_index().get(cleaned.lower(), cleaned)


def skills_in(text: str) -> list[str]:
    """Dictionary skills mentioned in a text. Ambiguous short names (C, R, Go) are skipped."""
    lowered = text.lower()
    # Plain substring checks first: far cheaper than the boundary regex, which then confirms.
    return [
        name
        for name, aliases, rx in _skill_patterns()
        if any(a in lowered for a in aliases) and rx.search(lowered)
    ]


def mentions(text: str, term: str) -> bool:
    return re.search(f"{_LEFT}{re.escape(term.lower())}{_RIGHT}", text.lower()) is not None


_NO_SPONSOR = [
    re.compile(p)
    for p in (
        r"\bno (?:visa |immigration |employment )?sponsorship\b",
        r"\b(?:not|unable to|cannot|can't|won't|will not|do not|does not|don't)\b[^.\n]{0,40}"
        r"\bsponsor",
        r"\bwithout (?:the )?(?:need for |requiring |current or future )?(?:\w+ ){0,3}"
        r"sponsorship\b",
        r"\bsponsorship (?:is |will )?not (?:be )?(?:available|provided|offered)\b",
    )
]
_CITIZENSHIP = [
    re.compile(p)
    for p in (
        r"\bmust (?:be|hold) (?:a )?(?:u\.?s\.?|united states) citizen",
        r"\b(?:u\.?s\.?|united states) citizenship (?:is )?required\b",
        r"\b(?:u\.?s\.?|united states) citizens? only\b",
    )
]
_CLEARANCE = re.compile(r"\b(?:security clearance|secret clearance|ts/sci|top secret clearance)\b")
_PHD = re.compile(r"\bph\.?\s?d\b|\bdoctoral degree\b")
_GRAD_PHRASE = re.compile(r"\b(?:graduat\w*|class of)\b[^.\n]{0,60}")
_YEAR = re.compile(r"\b20[2-4]\d\b")


@dataclass
class PostingSignals:
    skills: list[str] = field(default_factory=list)
    no_sponsorship: bool = False
    citizenship_required: bool = False
    clearance: bool = False
    mentions_phd: bool = False
    graduation_years: list[int] = field(default_factory=list)


def read_posting(title: str, description: str) -> PostingSignals:
    text = f"{title}\n{description}".lower()
    return PostingSignals(
        skills=skills_in(text),
        no_sponsorship=any(rx.search(text) for rx in _NO_SPONSOR),
        citizenship_required=any(rx.search(text) for rx in _CITIZENSHIP),
        clearance=_CLEARANCE.search(text) is not None,
        mentions_phd=_PHD.search(text) is not None,
        graduation_years=sorted(
            {int(y) for m in _GRAD_PHRASE.finditer(text) for y in _YEAR.findall(m.group())}
        ),
    )
