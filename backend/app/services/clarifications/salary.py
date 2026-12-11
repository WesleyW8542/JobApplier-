"""Salary-expectation answers tailored to the role's posted pay.

Deterministic, no AI: the answer quotes the posting's own pay and never goes below the
user's minimum. It is a suggestion like any other; the user approves it per application,
and it is never saved to the shared answer library (pay differs by role). Questions about
current or past pay are not answered here: they stay with the user.
"""

import re

from app.models.jobs import Job
from app.services.matching.pay import HOURS, Pay, money, parse_pay
from app.services.profile.schemas import ProfileOut

_PAY_WORDS = re.compile(
    r"\b(?:salary|compensation|pay|wages?|hourly rate|rate of pay|stipend)\b", re.IGNORECASE
)
_EXPECTATION = re.compile(
    r"\b(?:expect\w*|desired?|requirements?|required|looking for|range|ask(?:ing)?|"
    r"target|minimum|acceptable|willing)\b",
    re.IGNORECASE,
)
_HISTORY = re.compile(
    r"\b(?:current|currently|previous|prior|past|last|history|most recent|earn(?:ed|ing)?)\b",
    re.IGNORECASE,
)


def is_salary_expectation(question: str) -> bool:
    return bool(
        _PAY_WORDS.search(question)
        and _EXPECTATION.search(question)
        and not _HISTORY.search(question)
    )


def _in_period(hourly: float, period: str) -> str:
    value = hourly * HOURS[period]
    if period == "year":
        value = round(value / 1000) * 1000
    elif period == "month":
        value = round(value / 100) * 100
    return f"{money(value)} per {period}"


def _posted(pay: Pay) -> str:
    return pay.label() if pay.low != pay.high else f"{money(pay.low)} per {pay.period}"


def suggest(job: Job, profile: ProfileOut) -> tuple[str, list[dict]] | None:
    """(answer, citations), or None when there is nothing to base an answer on."""
    pay = parse_pay(job.salary_text, job.description)
    minimum = float(profile.min_hourly_pay) if profile.min_hourly_pay else None
    citations = []
    if pay:
        citations.append({"label": f"{job.company} posting · pay", "quote": pay.source})
    if minimum:
        citations.append(
            {"label": "Candidate Profile · minimum pay", "quote": f"{money(minimum)} per hour"}
        )

    if pay and (minimum is None or pay.hourly_low >= minimum):
        if pay.low == pay.high:
            answer = f"The posted pay of {_posted(pay)} for this role works for me."
        else:
            answer = (
                f"I'm comfortable with the posted range for this role ({_posted(pay)}), "
                "depending on the full offer."
            )
    elif pay and minimum and pay.hourly_high >= minimum:
        answer = (
            f"Within the posted range for this role ({_posted(pay)}), I'm looking for at "
            f"least {_in_period(minimum, pay.period)}."
        )
    elif minimum:
        # Pay not posted, or posted below the minimum: state the minimum honestly.
        period = pay.period if pay else "hour"
        answer = (
            f"I'm looking for at least {_in_period(minimum, period)}, depending on the "
            "role and location."
        )
    elif profile.salary_expectation:
        citations.append(
            {"label": "Candidate Profile · salary expectation", "quote": profile.salary_expectation}
        )
        answer = f"I'm looking for {profile.salary_expectation}, depending on the role."
    else:
        return None
    return answer, citations
